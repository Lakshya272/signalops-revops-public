from __future__ import annotations

import time

from models import (
    AccountRunResult,
    PolicyAccountDiff,
    PolicyApplyResponse,
    PolicyPreviewResponse,
    PolicyTierCounts,
    RoutingPolicy,
)
from services.db import run_store
from services.hubspot import patch_company_policy_fields
from services.scorer import compute_deterministic_score


def _tier_bucket(tier: str) -> str:
    if tier.startswith("Tier 1"):
        return "tier1"
    if tier.startswith("Tier 2"):
        return "tier2"
    return "tier3"


def _format_slack_delta(old_t1: int, new_t1: int) -> tuple[float, str]:
    if old_t1 == 0 and new_t1 == 0:
        return 0.0, "No change in Tier-1 Slack volume"
    if old_t1 == 0 and new_t1 > 0:
        return 100.0, f"+{new_t1} new Tier-1 Slack alert(s)"
    pct = round(((new_t1 - old_t1) / old_t1) * 100.0, 1)
    if pct == 0:
        return 0.0, "0% change in AE Slack volume"
    if pct < 0:
        return pct, f"{pct:.0f}% AE Slack noise ({old_t1} -> {new_t1} Tier-1)"
    return pct, f"+{pct:.0f}% Tier-1 Slack alerts ({old_t1} -> {new_t1} Tier-1)"


async def _evaluate_policy(
    candidate: RoutingPolicy,
) -> tuple[PolicyPreviewResponse, list[tuple[AccountRunResult, PolicyAccountDiff]]]:
    t0 = time.perf_counter()
    current_policy = await run_store.get_policy()
    runs = await run_store.list_runs(limit=200)

    cur_counts = {"tier1": 0, "tier2": 0, "tier3": 0}
    proj_counts = {"tier1": 0, "tier2": 0, "tier3": 0}
    changed: list[PolicyAccountDiff] = []
    affected_pairs: list[tuple[AccountRunResult, PolicyAccountDiff]] = []

    for run in runs:
        old_sb = run.score_breakdown
        cur_counts[_tier_bucket(old_sb.tier)] += 1

        if run.is_disqualified:
            proj_counts["tier3"] += 1
            continue

        new_sb = compute_deterministic_score(
            run.estimated_revenue_usd_billions,
            run.signals,
            policy=candidate,
            sic_description=run.sec_data.sic_description,
        )
        proj_counts[_tier_bucket(new_sb.tier)] += 1

        tier_changed = new_sb.tier != old_sb.tier or new_sb.routing_queue != old_sb.routing_queue
        score_changed = new_sb.total_score != old_sb.total_score or new_sb.recommended_play != old_sb.recommended_play

        if tier_changed or score_changed:
            diff = PolicyAccountDiff(
                run_id=run.id,
                company_name=run.company_name,
                domain=run.domain,
                old_score=old_sb.total_score,
                new_score=new_sb.total_score,
                old_tier=old_sb.tier,
                new_tier=new_sb.tier,
                old_queue=old_sb.routing_queue,
                new_queue=new_sb.routing_queue,
                old_play=old_sb.recommended_play,
                new_play=new_sb.recommended_play,
                tier_changed=tier_changed,
                score_changed=score_changed,
            )
            changed.append(diff)
            updated_run = run.model_copy(deep=True)
            updated_run.score_breakdown = new_sb
            affected_pairs.append((updated_run, diff))

    # Show tier-shifted accounts first in preview table
    changed.sort(key=lambda d: (not d.tier_changed, -abs(d.new_score - d.old_score)))
    delta_pct, delta_label = _format_slack_delta(cur_counts["tier1"], proj_counts["tier1"])
    elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))

    preview = PolicyPreviewResponse(
        current_policy=current_policy,
        candidate_policy=candidate,
        current_counts=PolicyTierCounts(**cur_counts),
        projected_counts=PolicyTierCounts(**proj_counts),
        slack_alert_delta_pct=delta_pct,
        slack_alert_delta_label=delta_label,
        changed_accounts=changed,
        all_affected_count=len(changed),
        elapsed_ms=elapsed_ms,
    )
    return preview, affected_pairs


async def preview_policy(candidate: RoutingPolicy) -> PolicyPreviewResponse:
    """Pure Python $0 dry-run simulation across all stored accounts (<20ms, 0 LLM calls)."""
    preview, _ = await _evaluate_policy(candidate)
    return preview


async def apply_policy(candidate: RoutingPolicy) -> PolicyApplyResponse:
    """Persist new policy in SQLite and PATCH ONLY affected HubSpot Company records."""
    preview, affected_pairs = await _evaluate_policy(candidate)
    saved_policy = await run_store.save_policy(candidate)

    hs_updated = 0
    hs_errors: list[str] = []

    for updated_run, _diff in affected_pairs:
        if not updated_run.is_disqualified:
            ok, err = await patch_company_policy_fields(
                company_id=updated_run.hubspot_sync.hubspot_company_id,
                domain=updated_run.domain,
                score_breakdown=updated_run.score_breakdown,
            )
            if ok:
                hs_updated += 1
                if updated_run.hubspot_sync.properties_written is not None:
                    updated_run.hubspot_sync.properties_written["revops_icp_score"] = (
                        updated_run.score_breakdown.total_score
                    )
                    updated_run.hubspot_sync.properties_written["revops_tier"] = (
                        updated_run.score_breakdown.tier
                    )
                    updated_run.hubspot_sync.properties_written["revops_recommended_play"] = (
                        updated_run.score_breakdown.recommended_play
                    )
                    updated_run.hubspot_sync.company_action = "updated"
            elif err:
                hs_errors.append(err)
        await run_store.save_run(updated_run)

    await run_store.add_watcher_event(
        event_type="policy_applied",
        message=(
            f"Policy saved (Tier-1 >= {saved_policy.tier1_cutoff}, Tier-2 >= {saved_policy.tier2_cutoff}). "
            f"Synced {hs_updated} changed HubSpot record(s). {preview.slack_alert_delta_label}."
        ),
    )

    return PolicyApplyResponse(
        policy=saved_policy,
        preview=preview,
        hubspot_updated_count=hs_updated,
        hubspot_errors=hs_errors,
    )

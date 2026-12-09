from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timezone

from models import (
    AccountRunResult,
    AnalyzeAccountRequest,
    BatchAccountItem,
    ExecutiveBrief,
    HubSpotSyncResult,
    InboundWebhookPayload,
    RoutingPolicy,
    RunTelemetry,
    ScoreBreakdown,
    ScoreComponent,
    SecFilingData,
    SlackAlertResult,
)
from services.collectors import (
    check_inbound_fast_gate,
    collect_all_sources,
    normalize_domain,
)
from services.db import run_store
from services.hubspot import sync_to_hubspot
from services.scorer import synthesize_and_score
from services.slack import dispatch_slack_alert

# Auditable Tavily Basic API unit cost (~$0.005 per basic query x 3 queries = ~$0.015)
TAVILY_COST_PER_QUERY_USD = 0.005

DEMO_SEED_ACCOUNTS: list[AnalyzeAccountRequest] = [
    AnalyzeAccountRequest(
        company_name="Albertsons",
        domain="albertsons.com",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
    AnalyzeAccountRequest(
        company_name="Truist Financial",
        domain="truist.com",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
    AnalyzeAccountRequest(
        company_name="Kroger",
        domain="kroger.com",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
    AnalyzeAccountRequest(
        company_name="Macy's",
        domain="macys.com",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
    AnalyzeAccountRequest(
        company_name="Kohl's",
        domain="kohls.com",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
    AnalyzeAccountRequest(
        company_name="Personal / University",
        domain="gmail.com",
        contact_name="Alex Rivera",
        contact_email="alex.student@gmail.com",
        contact_title="Computer Science Student",
        force_refresh=False,
        notify_slack=False,
        sync_hubspot=True,
        source_mode="seed_demo",
        trigger_source="seed_demo",
    ),
]


def _build_disqualified_score(reason: str, policy: RoutingPolicy) -> ScoreBreakdown:
    return ScoreBreakdown(
        total_score=5,
        tier="Tier 3 (Disqualified — Non-ICP)",
        routing_queue="Automated Marketing Nurture",
        recommended_play="Auto-Disqualify / Nurture",
        components=[
            ScoreComponent(
                key="revenue_icp",
                label="Revenue ICP Fit",
                points=5,
                max_points=policy.weight_revenue,
                rationale=reason,
            ),
            ScoreComponent(
                key="legacy_debt",
                label="Legacy Debt / AppMod.AI",
                points=0,
                max_points=policy.weight_legacy_debt,
                rationale="Heavy SEC/web collection skipped by non-ICP fast gate.",
            ),
            ScoreComponent(
                key="gcp_ai",
                label="GCP Cloud & AI",
                points=0,
                max_points=policy.weight_gcp_ai,
                rationale="Skipped by deterministic non-ICP ingress gate.",
            ),
            ScoreComponent(
                key="buying_trigger",
                label="Buying Window / Exec",
                points=0,
                max_points=policy.weight_exec_trigger,
                rationale="Inbound profile routed out of Enterprise AE queue to protect speed-to-lead SLA.",
            ),
        ],
    )


async def analyze_account(req: AnalyzeAccountRequest) -> AccountRunResult:
    """Execute full SignalOps pipeline (or <2s fast gate for non-ICP inbound leads) under active RevOps Policy."""
    await run_store.init()
    policy = await run_store.get_policy()
    t_start = time.perf_counter()
    clean_domain = normalize_domain(req.domain, req.company_name, req.contact_email)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. SQLite cache check unless force_refresh is requested
    if not req.force_refresh:
        cached = await run_store.find_cached_run(clean_domain, req.contact_email)
        if cached is not None:
            cached_copy = cached.model_copy(deep=True)
            cached_copy.telemetry.cached = True
            return cached_copy

    # 2. Fast Gate check for personal/free emails & non-ICP student/intern titles
    disqualified, disq_reason = check_inbound_fast_gate(
        req.contact_email,
        req.contact_title,
        clean_domain if req.contact_email else None,
    )

    if disqualified and disq_reason:
        breakdown = _build_disqualified_score(disq_reason, policy)
        brief = ExecutiveBrief(
            so_what=f"Inbound lead automatically disqualified at ingress: {disq_reason}",
            why_now="Fast-gated in under 2 seconds without spending SEC, Tavily, or LLM credits.",
            buying_committee_roles=["Automated Marketing Nurture"],
            tailored_opener="Thank you for your interest in Techolution. We have added you to our public enterprise AI engineering resource library.",
        )
        sec_empty = SecFilingData(matched=False, note="Skipped by non-ICP fast gate.")

        if req.sync_hubspot:
            hubspot_res = await sync_to_hubspot(
                company_name=req.company_name,
                domain=clean_domain,
                sec_data=sec_empty,
                estimated_revenue_billions=None,
                score_breakdown=breakdown,
                so_what=brief.so_what,
                tailored_opener=brief.tailored_opener,
                contact_name=req.contact_name,
                contact_email=req.contact_email,
                contact_title=req.contact_title,
                is_disqualified=True,
                target_company_id=req.target_hubspot_company_id,
            )
        else:
            hubspot_res = HubSpotSyncResult(mode="skipped")

        slack_res = SlackAlertResult(
            mode="skipped",
            sent=False,
            reason="Suppressed: Disqualified non-ICP lead routed to Marketing Nurture.",
        )

        total_ms = int((time.perf_counter() - t_start) * 1000)
        run = AccountRunResult(
            id=str(uuid.uuid4()),
            created_at=now_iso,
            source_mode=req.source_mode,
            trigger_source=req.trigger_source,
            company_name=req.company_name,
            domain=clean_domain,
            contact_name=req.contact_name,
            contact_email=req.contact_email,
            contact_title=req.contact_title,
            is_disqualified=True,
            disqualification_reason=disq_reason,
            sec_data=sec_empty,
            estimated_revenue_usd_billions=None,
            signals=[],
            executive_brief=brief,
            score_breakdown=breakdown,
            hubspot_sync=hubspot_res,
            slack_alert=slack_res,
            telemetry=RunTelemetry(
                latency_ms=total_ms,
                fast_gated=True,
                cached=False,
                estimated_cost_usd=0.0,
            ),
            collected_sources=[],
        )
        await run_store.save_run(run)
        return run

    # 3. Disambiguated Entity Resolution + Parallel Signal Collection (SEC EDGAR + 4x Tavily)
    entity, sec_data, web_sources, tavily_queries, collector_ms = await collect_all_sources(
        req.company_name,
        clean_domain,
    )

    display_company = (
        entity.brand_name
        if req.company_name.strip().islower() or len(req.company_name.strip()) <= 5
        else req.company_name.strip()
    )

    # 4. 2-Stage Signal-Locked Synthesis + Citation Guardrail + Configurable Deterministic Scoring
    effective_rev, verified_signals, brief, breakdown, synth_meta = await synthesize_and_score(
        company_name=display_company,
        domain=clean_domain,
        sec_data=sec_data,
        web_sources=web_sources,
        contact_title=req.contact_title,
        policy=policy,
    )

    # 5. Idempotent HubSpot Upsert (+ Contact Association if Inbound Lead)
    if req.sync_hubspot:
        hubspot_res = await sync_to_hubspot(
            company_name=display_company,
            domain=clean_domain,
            sec_data=sec_data,
            estimated_revenue_billions=effective_rev,
            score_breakdown=breakdown,
            so_what=brief.so_what,
            tailored_opener=brief.tailored_opener,
            contact_name=req.contact_name,
            contact_email=req.contact_email,
            contact_title=req.contact_title,
            is_disqualified=False,
            target_company_id=req.target_hubspot_company_id,
        )
    else:
        hubspot_res = HubSpotSyncResult(mode="skipped")

    # 6. Conditional Slack Block Kit Alert (driven by active policy tier1_cutoff)
    slack_res = await dispatch_slack_alert(
        company_name=display_company,
        estimated_revenue_billions=effective_rev,
        score_breakdown=breakdown,
        signals=verified_signals,
        tailored_opener=brief.tailored_opener,
        hubspot_sync=hubspot_res,
        tier1_cutoff=policy.tier1_cutoff,
        notify_slack=req.notify_slack,
        force_send=False,
        contact_name=req.contact_name,
        contact_title=req.contact_title,
    )

    total_ms = int((time.perf_counter() - t_start) * 1000)
    tavily_cost = round(tavily_queries * TAVILY_COST_PER_QUERY_USD, 6)
    gemini_cost = float(synth_meta.get("gemini_cost_usd", 0.0))
    total_cost = round(tavily_cost + gemini_cost, 6)

    run = AccountRunResult(
        id=str(uuid.uuid4()),
        created_at=now_iso,
        source_mode=req.source_mode,
        trigger_source=req.trigger_source,
        company_name=display_company,
        domain=clean_domain,
        contact_name=req.contact_name,
        contact_email=req.contact_email,
        contact_title=req.contact_title,
        is_disqualified=False,
        disqualification_reason=None,
        sec_data=sec_data,
        estimated_revenue_usd_billions=effective_rev,
        signals=verified_signals,
        executive_brief=brief,
        score_breakdown=breakdown,
        hubspot_sync=hubspot_res,
        slack_alert=slack_res,
        telemetry=RunTelemetry(
            latency_ms=total_ms,
            collector_latency_ms=collector_ms,
            llm_latency_ms=int(synth_meta.get("llm_latency_ms", 0)),
            verified_citations_count=int(synth_meta.get("verified_citations_count", len(verified_signals))),
            dropped_unverified_count=int(synth_meta.get("dropped_unverified_count", 0)),
            dropped_stale_count=int(synth_meta.get("dropped_stale_count", 0)),
            collected_urls_count=int(synth_meta.get("collected_urls_count", 0)),
            prompt_tokens=int(synth_meta.get("prompt_tokens", 0)),
            output_tokens=int(synth_meta.get("output_tokens", 0)),
            total_tokens=int(synth_meta.get("total_tokens", 0)),
            gemini_cost_usd=gemini_cost,
            tavily_cost_usd=tavily_cost,
            estimated_cost_usd=total_cost,
            model_used=synth_meta.get("model_used"),
            fast_gated=False,
            cached=False,
        ),
        collected_sources=web_sources,
    )
    await run_store.save_run(run)
    return run


async def handle_inbound_webhook(payload: InboundWebhookPayload) -> AccountRunResult:
    """Process a real inbound webhook payload (from web form, Marketo, HubSpot Workflow, or Zapier)."""
    inferred_company = (payload.company or "").strip()
    if not inferred_company and payload.email and "@" in payload.email:
        inferred_company = payload.email.split("@", 1)[1].split(".")[0].title()
    if not inferred_company:
        inferred_company = payload.domain or "Inbound Lead"

    req = AnalyzeAccountRequest(
        company_name=inferred_company,
        domain=payload.domain,
        contact_name=payload.name,
        contact_email=payload.email,
        contact_title=payload.title,
        force_refresh=True,
        notify_slack=True,
        sync_hubspot=True,
        source_mode="inbound_webhook",
        trigger_source=payload.source or "inbound_webhook",
    )
    run = await analyze_account(req)
    await run_store.add_watcher_event(
        event_type="inbound_webhook",
        message=(
            f"Inbound webhook ({payload.email or inferred_company}) -> "
            f"{run.score_breakdown.total_score}/100 ({run.score_breakdown.tier}) -> {run.score_breakdown.routing_queue}."
        ),
        company_name=run.company_name,
        hubspot_company_id=run.hubspot_sync.hubspot_company_id,
        run_id=run.id,
    )
    return run


async def analyze_batch(
    items: list[BatchAccountItem],
    *,
    force_refresh: bool = False,
    notify_slack: bool = False,
    sync_hubspot: bool = True,
    source_mode: str = "batch_csv",
) -> list[AccountRunResult]:
    """Run up to 10 accounts with bounded concurrency Semaphore(3)."""
    sem = asyncio.Semaphore(3)

    async def _worker(item: BatchAccountItem) -> AccountRunResult:
        async with sem:
            req = AnalyzeAccountRequest(
                company_name=item.company_name,
                domain=item.domain,
                contact_name=item.contact_name,
                contact_email=item.contact_email,
                contact_title=item.contact_title,
                force_refresh=force_refresh,
                notify_slack=notify_slack,
                sync_hubspot=sync_hubspot,
                source_mode=source_mode,  # type: ignore[arg-type]
                trigger_source=source_mode,
            )
            return await analyze_account(req)

    return list(await asyncio.gather(*[_worker(i) for i in items[:10]]))


async def run_seed_demo(force_refresh: bool = False, notify_slack: bool = False) -> list[AccountRunResult]:
    """Seed 5 Fortune 500 accounts + 1 non-ICP inbound lead with notify_slack=False by default."""
    sem = asyncio.Semaphore(3)

    async def _worker(template: AnalyzeAccountRequest) -> AccountRunResult:
        async with sem:
            req = template.model_copy(
                update={
                    "force_refresh": force_refresh,
                    "notify_slack": notify_slack,
                }
            )
            return await analyze_account(req)

    return list(await asyncio.gather(*[_worker(a) for a in DEMO_SEED_ACCOUNTS]))


async def resync_run_hubspot(run_id: str) -> AccountRunResult | None:
    run = await run_store.get_run(run_id)
    if not run:
        return None
    hubspot_res = await sync_to_hubspot(
        company_name=run.company_name,
        domain=run.domain,
        sec_data=run.sec_data,
        estimated_revenue_billions=run.estimated_revenue_usd_billions,
        score_breakdown=run.score_breakdown,
        so_what=run.executive_brief.so_what,
        tailored_opener=run.executive_brief.tailored_opener,
        contact_name=run.contact_name,
        contact_email=run.contact_email,
        contact_title=run.contact_title,
        is_disqualified=run.is_disqualified,
        target_company_id=run.hubspot_sync.hubspot_company_id,
    )
    run.hubspot_sync = hubspot_res
    await run_store.save_run(run)
    return run


async def renotify_run_slack(run_id: str) -> AccountRunResult | None:
    run = await run_store.get_run(run_id)
    if not run:
        return None
    policy = await run_store.get_policy()
    slack_res = await dispatch_slack_alert(
        company_name=run.company_name,
        estimated_revenue_billions=run.estimated_revenue_usd_billions,
        score_breakdown=run.score_breakdown,
        signals=run.signals,
        tailored_opener=run.executive_brief.tailored_opener,
        hubspot_sync=run.hubspot_sync,
        tier1_cutoff=policy.tier1_cutoff,
        notify_slack=True,
        force_send=True,
        contact_name=run.contact_name,
        contact_title=run.contact_title,
    )
    run.slack_alert = slack_res
    await run_store.save_run(run)
    return run

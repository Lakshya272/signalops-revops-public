from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

from config import settings
from models import DetectedSignal, HubSpotSyncResult, ScoreBreakdown, SlackAlertResult

logger = logging.getLogger(__name__)


def safe_truncate_sentence(text: str, max_chars: int = 380) -> str:
    """Truncate cleanly at the last complete sentence boundary or word boundary — NEVER mid-word."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned

    window = cleaned[: max_chars + 1]
    # 1. Prefer complete sentence boundary (., !, ?)
    last_sent = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if last_sent >= int(max_chars * 0.45):
        return window[: last_sent + 1].strip()
    if window.endswith((".", "!", "?")):
        return window.strip()

    # 2. Fallback to last clean word boundary + ellipsis
    last_space = window.rfind(" ")
    if last_space > 0:
        return window[:last_space].rstrip(",;:- ") + "..."
    return cleaned[:max_chars]


def build_slack_block_kit_payload(
    *,
    company_name: str,
    estimated_revenue_billions: float | None,
    score_breakdown: ScoreBreakdown,
    signals: list[DetectedSignal],
    tailored_opener: str,
    hubspot_sync: HubSpotSyncResult,
    tier1_cutoff: int = 82,
    contact_name: str | None = None,
    contact_title: str | None = None,
) -> dict[str, Any]:
    score = score_breakdown.total_score
    rev_str = f"${estimated_revenue_billions:.2f}B" if estimated_revenue_billions is not None else "Unverified / Private"
    prefix = "Tier-1 Enterprise Signal" if score >= tier1_cutoff else "SignalOps Account Alert"
    header_text = f"{prefix}: {company_name} ({score}/100)"

    fields = [
        {"type": "mrkdwn", "text": f"*Revenue Scale:*\n{rev_str}"},
        {"type": "mrkdwn", "text": f"*Account Tier:*\n{score_breakdown.tier}"},
        {"type": "mrkdwn", "text": f"*Recommended Play:*\n{score_breakdown.recommended_play}"},
        {"type": "mrkdwn", "text": f"*Routing Queue:*\n{score_breakdown.routing_queue}"},
    ]

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": safe_truncate_sentence(header_text, 148)},
        },
        {"type": "section", "fields": fields},
    ]

    if contact_name or contact_title:
        lead_line = " | ".join(p for p in [contact_name, contact_title] if p)
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"*Inbound Buyer:* {lead_line}"}],
            }
        )

    top_signals = signals[:2]
    if top_signals:
        bullet_lines = [
            f"• *[{s.category.replace('_', ' ').upper()}]* <{s.source_url}|{s.title}>"
            for s in top_signals
        ]
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": "*Top Verified Signals:*\n" + "\n".join(bullet_lines),
                },
            }
        )

    if tailored_opener:
        safe_opener = safe_truncate_sentence(tailored_opener, max_chars=380)
        blocks.append(
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Suggested AE Opener:*\n>{safe_opener}",
                },
            }
        )

    crm_url = hubspot_sync.hubspot_company_url or hubspot_sync.hubspot_contact_url
    if crm_url:
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Open Live Record in HubSpot"},
                        "url": crm_url,
                        "style": "primary",
                    }
                ],
            }
        )

    return {
        "text": f"{header_text} | {score_breakdown.recommended_play} -> {score_breakdown.routing_queue}",
        "blocks": blocks,
    }


async def dispatch_slack_alert(
    *,
    company_name: str,
    estimated_revenue_billions: float | None,
    score_breakdown: ScoreBreakdown,
    signals: list[DetectedSignal],
    tailored_opener: str,
    hubspot_sync: HubSpotSyncResult,
    tier1_cutoff: int = 82,
    notify_slack: bool = True,
    force_send: bool = False,
    contact_name: str | None = None,
    contact_title: str | None = None,
) -> SlackAlertResult:
    """Send Slack Block Kit alert for Tier-1 accounts (or manual override) with graceful dry-run fallback."""
    payload = build_slack_block_kit_payload(
        company_name=company_name,
        estimated_revenue_billions=estimated_revenue_billions,
        score_breakdown=score_breakdown,
        signals=signals,
        tailored_opener=tailored_opener,
        hubspot_sync=hubspot_sync,
        tier1_cutoff=tier1_cutoff,
        contact_name=contact_name,
        contact_title=contact_title,
    )

    if not force_send:
        if not notify_slack:
            return SlackAlertResult(
                mode="skipped",
                sent=False,
                reason="Auto-alert suppressed for seed/batch run (manual Send Alert Now available).",
                payload=payload,
            )
        if score_breakdown.total_score < tier1_cutoff:
            return SlackAlertResult(
                mode="skipped",
                sent=False,
                reason=f"Score {score_breakdown.total_score}/100 below active Tier-1 threshold (>= {tier1_cutoff}).",
                payload=payload,
            )

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if not settings.slack_enabled:
        return SlackAlertResult(
            mode="dry_run",
            sent=False,
            reason="SLACK_WEBHOOK_URL not configured; returning dry-run Block Kit payload.",
            payload=payload,
            sent_at=now_utc,
        )

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(settings.slack_webhook_url, json=payload)
            ok = resp.status_code == 200 and resp.text.strip().lower() == "ok"
            return SlackAlertResult(
                mode="live" if ok else "error",
                sent=ok,
                reason="Delivered to #revops-account-alerts." if ok else f"Slack HTTP {resp.status_code}: {resp.text[:150]}",
                http_status=resp.status_code,
                payload=payload,
                sent_at=now_utc if ok else None,
            )
    except Exception as exc:  # noqa: BLE001
        logger.error("Slack dispatch failed for %s: %s", company_name, exc)
        return SlackAlertResult(
            mode="error",
            sent=False,
            reason=f"Slack dispatch error: {exc}",
            payload=payload,
        )

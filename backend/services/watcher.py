from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx

from config import settings
from models import AnalyzeAccountRequest, AutomationStatusResponse
from services.db import run_store
from services.pipeline import analyze_account

logger = logging.getLogger(__name__)

HUBSPOT_SEARCH_URL = "https://api.hubapi.com/crm/v3/objects/companies/search"


class HubSpotAutoWatcher:
    """Autonomous background watcher polling HubSpot NA2 for un-enriched Companies."""

    def __init__(self, poll_interval_seconds: int = 20, enabled: bool = True) -> None:
        self.enabled: bool = enabled
        self.poll_interval_seconds: int = poll_interval_seconds
        self.last_poll_at: str | None = None
        self.is_polling: bool = False
        self._in_progress: set[str] = set()
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="hubspot-auto-watcher")
        await run_store.add_watcher_event(
            event_type="watcher_started",
            message=f"HubSpot Auto-Watcher active (polling every {self.poll_interval_seconds}s for un-enriched companies).",
        )

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def configure(self, enabled: bool, poll_interval_seconds: int | None = None) -> AutomationStatusResponse:
        self.enabled = enabled
        if poll_interval_seconds is not None:
            self.poll_interval_seconds = max(5, min(300, poll_interval_seconds))
        state_word = "resumed" if enabled else "paused"
        await run_store.add_watcher_event(
            event_type="watcher_toggled",
            message=f"HubSpot Auto-Watcher {state_word} (interval: {self.poll_interval_seconds}s).",
        )
        return await self.get_status()

    async def _loop(self) -> None:
        # Short initial delay so startup completes cleanly before first poll
        await asyncio.sleep(3)
        while not self._stop_event.is_set():
            if self.enabled:
                try:
                    await self.poll_once()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("HubSpot watcher poll loop error: %s", exc)
            # Interruptible sleep in 1s increments
            for _ in range(self.poll_interval_seconds):
                if self._stop_event.is_set():
                    break
                await asyncio.sleep(1)

    async def poll_once(self) -> int:
        """Query HubSpot for Companies missing revops_last_enriched_at with a domain, and auto-enrich them."""
        if self.is_polling:
            return 0
        self.is_polling = True
        self.last_poll_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        processed_this_tick = 0

        try:
            if not settings.hubspot_enabled:
                return 0

            headers = {
                "Authorization": f"Bearer {settings.hubspot_access_token}",
                "Content-Type": "application/json",
            }
            search_body = {
                "filterGroups": [
                    {
                        "filters": [
                            {
                                "propertyName": "revops_last_enriched_at",
                                "operator": "NOT_HAS_PROPERTY",
                            },
                            {
                                "propertyName": "domain",
                                "operator": "HAS_PROPERTY",
                            },
                        ]
                    }
                ],
                "properties": ["name", "domain", "createdate"],
                "sorts": [{"propertyName": "createdate", "direction": "DESCENDING"}],
                "limit": 5,
            }

            async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
                resp = await client.post(HUBSPOT_SEARCH_URL, json=search_body)
                if resp.status_code != 200:
                    logger.warning("HubSpot watcher search HTTP %s: %s", resp.status_code, resp.text[:200])
                    return 0
                candidates = resp.json().get("results", [])

            for rec in candidates:
                company_id = str(rec.get("id") or "")
                props = rec.get("properties") or {}
                domain = (props.get("domain") or "").strip().lower()
                name = (props.get("name") or domain).strip()
                if not company_id or not domain:
                    continue

                # Never double-process across concurrent or subsequent ticks
                if company_id in self._in_progress:
                    continue
                if await run_store.is_watcher_processed(company_id):
                    continue

                self._in_progress.add(company_id)
                try:
                    await run_store.add_watcher_event(
                        event_type="auto_detected",
                        message=f"Detected un-enriched HubSpot Company '{name}' ({domain}); starting autonomous enrichment.",
                        company_name=name,
                        hubspot_company_id=company_id,
                    )
                    run = await analyze_account(
                        AnalyzeAccountRequest(
                            company_name=name,
                            domain=domain,
                            force_refresh=True,
                            notify_slack=True,
                            sync_hubspot=True,
                            source_mode="hubspot_auto_watcher",
                            trigger_source="hubspot_auto_watcher",
                            target_hubspot_company_id=company_id,
                        )
                    )
                    await run_store.mark_watcher_processed(company_id, domain, run.id)
                    processed_this_tick += 1
                    slack_note = " + Slack alert sent" if run.slack_alert.sent else ""
                    await run_store.add_watcher_event(
                        event_type="auto_enriched",
                        message=(
                            f"Auto-enriched {run.company_name}: {run.score_breakdown.total_score}/100 "
                            f"({run.score_breakdown.tier}) patched to HubSpot{slack_note}."
                        ),
                        company_name=run.company_name,
                        hubspot_company_id=company_id,
                        run_id=run.id,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.error("Auto-watcher failed on HubSpot company %s (%s): %s", company_id, domain, exc)
                    await run_store.add_watcher_event(
                        event_type="auto_error",
                        message=f"Failed auto-enriching {name} ({domain}): {str(exc)[:140]}",
                        company_name=name,
                        hubspot_company_id=company_id,
                    )
                finally:
                    self._in_progress.discard(company_id)

            return processed_this_tick
        finally:
            self.is_polling = False

    async def get_status(self) -> AutomationStatusResponse:
        count = await run_store.count_watcher_processed()
        events = await run_store.list_watcher_events(limit=20)
        return AutomationStatusResponse(
            enabled=self.enabled,
            poll_interval_seconds=self.poll_interval_seconds,
            last_poll_at=self.last_poll_at,
            auto_processed_count=count,
            is_polling=self.is_polling,
            recent_events=events,
        )


hubspot_watcher = HubSpotAutoWatcher(poll_interval_seconds=20, enabled=True)

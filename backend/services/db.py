from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from config import settings
from models import AccountRunResult, AggregateMetrics, AutomationEvent, RoutingPolicy

logger = logging.getLogger(__name__)

DEFAULT_SNAPSHOT_PATH = settings.db_path.parent / "demo_seed_snapshot.json"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS account_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    source_mode TEXT NOT NULL,
    company_name TEXT NOT NULL,
    domain TEXT NOT NULL,
    contact_email TEXT,
    is_disqualified INTEGER NOT NULL DEFAULT 0,
    total_score INTEGER NOT NULL,
    tier TEXT NOT NULL,
    recommended_play TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    estimated_cost_usd REAL NOT NULL,
    verified_citations_count INTEGER NOT NULL DEFAULT 0,
    dropped_unverified_count INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_domain ON account_runs(domain);
CREATE INDEX IF NOT EXISTS idx_runs_created_at ON account_runs(created_at DESC);

CREATE TABLE IF NOT EXISTS hubspot_id_cache (
    object_type TEXT NOT NULL,
    lookup_key TEXT NOT NULL,
    hubspot_id TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (object_type, lookup_key)
);

CREATE TABLE IF NOT EXISTS routing_policies (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    policy_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watcher_processed_ids (
    hubspot_company_id TEXT PRIMARY KEY,
    domain TEXT,
    run_id TEXT,
    processed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watcher_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    company_name TEXT,
    hubspot_company_id TEXT,
    run_id TEXT
);
"""


class RunStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(CREATE_TABLE_SQL)
            await db.commit()

    async def save_run(self, run: AccountRunResult) -> None:
        payload = run.model_dump_json()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO account_runs (
                    id, created_at, source_mode, company_name, domain, contact_email,
                    is_disqualified, total_score, tier, recommended_play,
                    latency_ms, estimated_cost_usd, verified_citations_count,
                    dropped_unverified_count, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.created_at,
                    run.source_mode,
                    run.company_name,
                    run.domain.lower(),
                    (run.contact_email or "").lower() or None,
                    1 if run.is_disqualified else 0,
                    run.score_breakdown.total_score,
                    run.score_breakdown.tier,
                    run.score_breakdown.recommended_play,
                    run.telemetry.latency_ms,
                    run.telemetry.estimated_cost_usd,
                    run.telemetry.verified_citations_count,
                    run.telemetry.dropped_unverified_count,
                    payload,
                ),
            )
            await db.commit()

    async def get_run(self, run_id: str) -> AccountRunResult | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM account_runs WHERE id = ?",
                (run_id,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            return AccountRunResult.model_validate_json(row[0])

    async def find_cached_run(
        self,
        domain: str,
        contact_email: str | None = None,
    ) -> AccountRunResult | None:
        async with aiosqlite.connect(self.db_path) as db:
            if contact_email:
                cursor = await db.execute(
                    """
                    SELECT payload_json FROM account_runs
                    WHERE domain = ? AND contact_email = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (domain.lower(), contact_email.lower()),
                )
            else:
                cursor = await db.execute(
                    """
                    SELECT payload_json FROM account_runs
                    WHERE domain = ? AND (contact_email IS NULL OR contact_email = '')
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (domain.lower(),),
                )
            row = await cursor.fetchone()
            if not row:
                return None
            return AccountRunResult.model_validate_json(row[0])

    async def list_runs(self, limit: int = 50, include_history: bool = False) -> list[AccountRunResult]:
        async with aiosqlite.connect(self.db_path) as db:
            if include_history:
                cursor = await db.execute(
                    "SELECT payload_json FROM account_runs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                )
            else:
                # Always return only the latest run per unique (domain, contact_email) so the UI queue never duplicates accounts
                cursor = await db.execute(
                    """
                    SELECT payload_json FROM (
                        SELECT
                            payload_json,
                            created_at,
                            ROW_NUMBER() OVER (
                                PARTITION BY LOWER(domain), COALESCE(LOWER(contact_email), '')
                                ORDER BY created_at DESC
                            ) AS rn
                        FROM account_runs
                    )
                    WHERE rn = 1
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (limit,),
                )
            rows = await cursor.fetchall()
            results: list[AccountRunResult] = []
            for (raw_json,) in rows:
                try:
                    results.append(AccountRunResult.model_validate_json(raw_json))
                except Exception:  # noqa: BLE001
                    continue
            return results

    async def delete_run(self, run_id: str) -> bool:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("DELETE FROM account_runs WHERE id = ?", (run_id,))
            await db.commit()
            return cursor.rowcount > 0

    async def delete_all_runs(self) -> None:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM account_runs")
            await db.commit()

    async def get_metrics(self) -> AggregateMetrics:
        runs = await self.list_runs(limit=500)
        total = len(runs)
        if total == 0:
            return AggregateMetrics(
                total_runs=0,
                tier1_count=0,
                tier2_count=0,
                tier3_count=0,
                avg_latency_ms=0,
                avg_cost_usd=0.0,
                total_cost_usd=0.0,
                est_analyst_hours_saved=0.0,
                total_verified_citations=0,
                total_dropped_citations=0,
            )

        tier1 = sum(1 for r in runs if r.score_breakdown.tier.startswith("Tier 1"))
        tier2 = sum(1 for r in runs if r.score_breakdown.tier.startswith("Tier 2"))
        tier3 = total - tier1 - tier2
        avg_latency = int(sum(r.telemetry.latency_ms for r in runs) / total)
        total_cost = round(sum(r.telemetry.estimated_cost_usd for r in runs), 4)
        avg_cost = round(total_cost / total, 4)
        hours_saved = round(
            sum(0.25 if r.telemetry.fast_gated else 4.0 for r in runs),
            1,
        )
        verified_total = sum(r.telemetry.verified_citations_count for r in runs)
        dropped_total = sum(r.telemetry.dropped_unverified_count for r in runs)

        return AggregateMetrics(
            total_runs=total,
            tier1_count=tier1,
            tier2_count=tier2,
            tier3_count=tier3,
            avg_latency_ms=avg_latency,
            avg_cost_usd=avg_cost,
            total_cost_usd=total_cost,
            est_analyst_hours_saved=hours_saved,
            total_verified_citations=verified_total,
            total_dropped_citations=dropped_total,
        )

    # ---- HubSpot ID Cache ----
    async def get_cached_hubspot_id(self, object_type: str, lookup_key: str) -> str | None:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT hubspot_id FROM hubspot_id_cache WHERE object_type = ? AND lookup_key = ?",
                (object_type, lookup_key.strip().lower()),
            )
            row = await cursor.fetchone()
            return str(row[0]) if row else None

    async def set_cached_hubspot_id(
        self, object_type: str, lookup_key: str, hubspot_id: str, updated_at: str
    ) -> None:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO hubspot_id_cache (object_type, lookup_key, hubspot_id, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (object_type, lookup_key.strip().lower(), str(hubspot_id), updated_at),
            )
            await db.commit()

    # ---- RevOps Routing Policy ----
    async def get_policy(self) -> RoutingPolicy:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT policy_json FROM routing_policies WHERE id = 1")
            row = await cursor.fetchone()
            if row:
                try:
                    return RoutingPolicy.model_validate_json(row[0])
                except Exception:  # noqa: BLE001
                    pass
        default_policy = RoutingPolicy(
            updated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        )
        await self.save_policy(default_policy)
        return default_policy

    async def save_policy(self, policy: RoutingPolicy) -> RoutingPolicy:
        await self.init()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        saved = policy.model_copy(update={"updated_at": now_utc})
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO routing_policies (id, policy_json, updated_at)
                VALUES (1, ?, ?)
                """,
                (saved.model_dump_json(), now_utc),
            )
            await db.commit()
        return saved

    # ---- HubSpot Auto-Watcher State ----
    async def is_watcher_processed(self, hubspot_company_id: str) -> bool:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM watcher_processed_ids WHERE hubspot_company_id = ?",
                (str(hubspot_company_id),),
            )
            return (await cursor.fetchone()) is not None

    async def mark_watcher_processed(
        self,
        hubspot_company_id: str,
        domain: str | None,
        run_id: str | None,
    ) -> None:
        await self.init()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO watcher_processed_ids (
                    hubspot_company_id, domain, run_id, processed_at
                ) VALUES (?, ?, ?, ?)
                """,
                (str(hubspot_company_id), domain, run_id, now_utc),
            )
            await db.commit()

    async def count_watcher_processed(self) -> int:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM watcher_processed_ids")
            row = await cursor.fetchone()
            return int(row[0]) if row else 0

    async def add_watcher_event(
        self,
        event_type: str,
        message: str,
        company_name: str | None = None,
        hubspot_company_id: str | None = None,
        run_id: str | None = None,
    ) -> AutomationEvent:
        await self.init()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                INSERT INTO watcher_events (
                    timestamp, event_type, message, company_name, hubspot_company_id, run_id
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now_utc, event_type, message, company_name, hubspot_company_id, run_id),
            )
            event_id = cursor.lastrowid
            # Keep table bounded to last 100 events
            await db.execute(
                """
                DELETE FROM watcher_events
                WHERE id NOT IN (SELECT id FROM watcher_events ORDER BY id DESC LIMIT 100)
                """
            )
            await db.commit()
        return AutomationEvent(
            id=event_id,
            timestamp=now_utc,
            event_type=event_type,
            message=message,
            company_name=company_name,
            hubspot_company_id=hubspot_company_id,
            run_id=run_id,
        )

    async def list_watcher_events(self, limit: int = 20) -> list[AutomationEvent]:
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT id, timestamp, event_type, message, company_name, hubspot_company_id, run_id
                FROM watcher_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            return [
                AutomationEvent(
                    id=r[0],
                    timestamp=r[1],
                    event_type=r[2],
                    message=r[3],
                    company_name=r[4],
                    hubspot_company_id=r[5],
                    run_id=r[6],
                )
                for r in rows
            ]

    # ---- Demo Snapshot Export & Startup Auto-Hydration ----
    async def export_demo_snapshot(self, snapshot_path: Path | None = None) -> int:
        target = snapshot_path or DEFAULT_SNAPSHOT_PATH
        runs = await self.list_runs(limit=100)
        policy = await self.get_policy()
        # Deduplicate to latest run per (domain, contact_email) for a spotless demo snapshot
        seen: set[tuple[str, str]] = set()
        unique_runs: list[dict] = []
        for r in runs:
            key = (r.domain.lower(), (r.contact_email or "").lower())
            if key in seen:
                continue
            seen.add(key)
            unique_runs.append(r.model_dump())

        snapshot = {
            "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "policy": policy.model_dump(),
            "runs": unique_runs,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        return len(unique_runs)

    async def hydrate_from_snapshot_if_empty(self, snapshot_path: Path | None = None) -> int:
        """Auto-hydrate SQLite on startup if empty (for stateless Render restarts without API/Slack spend)."""
        await self.init()
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM account_runs")
            row = await cursor.fetchone()
            existing_count = int(row[0]) if row else 0
        if existing_count > 0:
            return 0

        target = snapshot_path or DEFAULT_SNAPSHOT_PATH
        if not target.exists():
            return 0

        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            if "policy" in data:
                await self.save_policy(RoutingPolicy.model_validate(data["policy"]))
            hydrated = 0
            for raw_run in data.get("runs", []):
                run = AccountRunResult.model_validate(raw_run)
                await self.save_run(run)
                if run.hubspot_sync.hubspot_company_id and run.domain:
                    await self.set_cached_hubspot_id(
                        "companies",
                        run.domain,
                        run.hubspot_sync.hubspot_company_id,
                        run.created_at,
                    )
                if run.hubspot_sync.hubspot_contact_id and run.contact_email:
                    await self.set_cached_hubspot_id(
                        "contacts",
                        run.contact_email,
                        run.hubspot_sync.hubspot_contact_id,
                        run.created_at,
                    )
                hydrated += 1
            logger.info("Auto-hydrated %d runs from %s (0 API calls).", hydrated, target.name)
            return hydrated
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to auto-hydrate snapshot %s: %s", target, exc)
            return 0


run_store = RunStore()

from __future__ import annotations

import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from models import (
    AccountRunResult,
    AnalyzeAccountRequest,
    AutomationStatusResponse,
    BatchAccountItem,
    BatchAnalyzeRequest,
    InboundWebhookPayload,
    PolicyApplyResponse,
    PolicyPreviewResponse,
    RoutingPolicy,
    RunsListResponse,
    WatcherConfigRequest,
)
from services.db import run_store
from services.gemini_client import get_gemini_status
from services.pipeline import (
    analyze_account,
    analyze_batch,
    handle_inbound_webhook,
    renotify_run_slack,
    resync_run_hubspot,
    run_seed_demo,
)
from services.policy import apply_policy, preview_policy
from services.watcher import hubspot_watcher

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("signalops")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await run_store.init()
    await run_store.hydrate_from_snapshot_if_empty()
    await hubspot_watcher.start()
    try:
        yield
    finally:
        await hubspot_watcher.stop()


app = FastAPI(
    title="SignalOps RevOps Automation & Governance API",
    version="2.0.0",
    description="Zero-touch Enterprise Account Intelligence, Configurable RevOps Routing Policy Control Plane, HubSpot NA2 Auto-Watcher & Slack Block Kit Engine.",
    lifespan=lifespan,
)

_allowed_origins = sorted(
    {
        *(o.strip().rstrip("/") for o in settings.cors_origins if o.strip()),
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    }
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_origin_regex=r"^https://.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    """Live integration status check (never exposes raw secret values)."""
    gemini = await asyncio.to_thread(get_gemini_status)

    hubspot_status = "not_configured"
    if settings.hubspot_enabled:
        try:
            async with httpx.AsyncClient(
                headers={"Authorization": f"Bearer {settings.hubspot_access_token}"},
                timeout=6.0,
            ) as client:
                r = await client.get("https://api.hubapi.com/crm/v3/objects/companies?limit=1")
                hubspot_status = "connected" if r.status_code == 200 else f"error_{r.status_code}"
        except Exception:  # noqa: BLE001
            hubspot_status = "unreachable"

    return {
        "status": "ok",
        "integrations": {
            "sec_edgar": {
                "status": "connected",
                "user_agent_configured": bool(settings.sec_user_agent),
            },
            "tavily": {
                "status": "connected" if bool(settings.tavily_api_key) else "not_configured",
            },
            "gemini": gemini,
            "hubspot": {
                "status": hubspot_status,
                "mode": "live" if settings.hubspot_enabled else "dry_run",
                "portal_id": settings.hubspot_portal_id or None,
                "region": "na2" if "na2" in settings.hubspot_app_base_url else "global",
            },
            "slack": {
                "status": "connected" if settings.slack_enabled else "dry_run",
                "mode": "live" if settings.slack_enabled else "dry_run",
                "channel": "#revops-account-alerts",
            },
        },
    }


# ---- Zero-Touch Automation & Webhooks ----
@app.get("/api/automation/status", response_model=AutomationStatusResponse)
async def api_automation_status() -> AutomationStatusResponse:
    return await hubspot_watcher.get_status()


@app.post("/api/automation/watcher", response_model=AutomationStatusResponse)
async def api_toggle_watcher(cfg: WatcherConfigRequest) -> AutomationStatusResponse:
    return await hubspot_watcher.configure(
        enabled=cfg.enabled,
        poll_interval_seconds=cfg.poll_interval_seconds,
    )


@app.post("/api/automation/poll-now")
async def api_poll_now() -> dict[str, Any]:
    processed = await hubspot_watcher.poll_once()
    status = await hubspot_watcher.get_status()
    return {"processed_count": processed, "status": status.model_dump()}


@app.post("/api/webhooks/inbound", response_model=AccountRunResult)
async def api_inbound_webhook(payload: InboundWebhookPayload) -> AccountRunResult:
    if not payload.email and not payload.company and not payload.domain:
        raise HTTPException(
            status_code=400,
            detail="Webhook payload requires at least one of: email, company, or domain.",
        )
    try:
        return await handle_inbound_webhook(payload)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Inbound webhook failed")
        raise HTTPException(status_code=500, detail=f"Inbound webhook failed: {exc}") from exc


# ---- Live RevOps Policy Control Plane ----
@app.get("/api/policy", response_model=RoutingPolicy)
async def api_get_policy() -> RoutingPolicy:
    return await run_store.get_policy()


@app.post("/api/policy/preview", response_model=PolicyPreviewResponse)
async def api_preview_policy(candidate: RoutingPolicy) -> PolicyPreviewResponse:
    if candidate.tier2_cutoff >= candidate.tier1_cutoff:
        raise HTTPException(
            status_code=400,
            detail="tier2_cutoff must be strictly lower than tier1_cutoff.",
        )
    return await preview_policy(candidate)


@app.post("/api/policy/apply", response_model=PolicyApplyResponse)
async def api_apply_policy(candidate: RoutingPolicy) -> PolicyApplyResponse:
    if candidate.tier2_cutoff >= candidate.tier1_cutoff:
        raise HTTPException(
            status_code=400,
            detail="tier2_cutoff must be strictly lower than tier1_cutoff.",
        )
    return await apply_policy(candidate)


# ---- Analysis & Runs ----
@app.post("/api/analyze/account", response_model=AccountRunResult)
async def api_analyze_account(req: AnalyzeAccountRequest) -> AccountRunResult:
    try:
        return await analyze_account(req)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Account analysis failed for %s", req.company_name)
        raise HTTPException(status_code=500, detail=f"Analysis pipeline failed: {exc}") from exc


def _parse_csv_accounts(raw_csv: str) -> list[BatchAccountItem]:
    reader = csv.DictReader(io.StringIO(raw_csv.lstrip("\ufeff")))
    items: list[BatchAccountItem] = []
    for row in reader:
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        company = norm.get("company_name") or norm.get("company") or norm.get("account") or norm.get("name") or ""
        if not company:
            continue
        items.append(
            BatchAccountItem(
                company_name=company,
                domain=norm.get("domain") or norm.get("website") or None,
                contact_name=norm.get("contact_name") or None,
                contact_email=norm.get("contact_email") or norm.get("email") or None,
                contact_title=norm.get("contact_title") or norm.get("title") or None,
            )
        )
        if len(items) >= 10:
            break
    return items


@app.post("/api/analyze/batch", response_model=list[AccountRunResult])
async def api_analyze_batch(request: Request) -> list[AccountRunResult]:
    """Accept either application/json (BatchAnalyzeRequest) or multipart/form-data CSV upload (up to 10 accounts)."""
    content_type = request.headers.get("content-type", "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Missing 'file' CSV upload in multipart form.")
        raw_bytes = await upload.read()
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        items = _parse_csv_accounts(raw_text)
        if not items:
            raise HTTPException(
                status_code=400,
                detail="CSV contained no valid rows with a 'company_name' or 'company' column.",
            )
        force_refresh = str(form.get("force_refresh", "false")).lower() == "true"
        notify_slack = str(form.get("notify_slack", "false")).lower() == "true"
        sync_hubspot = str(form.get("sync_hubspot", "true")).lower() != "false"
        return await analyze_batch(
            items,
            force_refresh=force_refresh,
            notify_slack=notify_slack,
            sync_hubspot=sync_hubspot,
            source_mode="batch_csv",
        )

    body = await request.json()
    req = BatchAnalyzeRequest.model_validate(body)
    return await analyze_batch(
        req.accounts,
        force_refresh=req.force_refresh,
        notify_slack=req.notify_slack,
        sync_hubspot=req.sync_hubspot,
        source_mode="batch_csv",
    )


@app.get("/api/runs", response_model=RunsListResponse)
async def api_list_runs(limit: int = 50) -> RunsListResponse:
    runs = await run_store.list_runs(limit=min(max(limit, 1), 200))
    metrics = await run_store.get_metrics()
    return RunsListResponse(runs=runs, metrics=metrics)


@app.get("/api/runs/{run_id}", response_model=AccountRunResult)
async def api_get_run(run_id: str) -> AccountRunResult:
    run = await run_store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.delete("/api/runs/{run_id}")
async def api_delete_run(run_id: str) -> dict[str, Any]:
    deleted = await run_store.delete_run(run_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"deleted": True, "id": run_id}


@app.post("/api/runs/{run_id}/sync-hubspot", response_model=AccountRunResult)
async def api_resync_hubspot(run_id: str) -> AccountRunResult:
    run = await resync_run_hubspot(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.post("/api/runs/{run_id}/notify-slack", response_model=AccountRunResult)
async def api_notify_slack(run_id: str) -> AccountRunResult:
    run = await renotify_run_slack(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@app.post("/api/seed-demo", response_model=RunsListResponse)
async def api_seed_demo(force_refresh: bool = False, notify_slack: bool = False) -> RunsListResponse:
    """Populate 5 Fortune 500 accounts + 1 non-ICP lead (notify_slack=False by default for clean channel hygiene)."""
    await run_seed_demo(force_refresh=force_refresh, notify_slack=notify_slack)
    runs = await run_store.list_runs(limit=50)
    metrics = await run_store.get_metrics()
    return RunsListResponse(runs=runs, metrics=metrics)

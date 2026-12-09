from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import httpx

# Allow running directly as `python scripts/bootstrap_hubspot.py`
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402

HUBSPOT_API_BASE = "https://api.hubapi.com"

COMPANY_PROPERTIES = [
    {
        "name": "revops_icp_score",
        "label": "RevOps ICP Score",
        "type": "number",
        "fieldType": "number",
        "groupName": "companyinformation",
        "description": "Deterministic 0-100 Enterprise Readiness Score computed by SignalOps.",
    },
    {
        "name": "revops_tier",
        "label": "RevOps Account Tier",
        "type": "string",
        "fieldType": "text",
        "groupName": "companyinformation",
        "description": "Account tier routing classification (Tier 1 / Tier 2 / Tier 3).",
    },
    {
        "name": "revops_recommended_play",
        "label": "Recommended Techolution Play",
        "type": "string",
        "fieldType": "text",
        "groupName": "companyinformation",
        "description": "Mapped Techolution GTM offer (AppMod.AI, GCP/Gemini Co-Sell, or FEA).",
    },
    {
        "name": "revops_signal_summary",
        "label": "AI Signal Summary",
        "type": "string",
        "fieldType": "textarea",
        "groupName": "companyinformation",
        "description": "Citation-grounded commercial intelligence summary.",
    },
    {
        "name": "revops_buying_hook",
        "label": "AE Outreach Hook",
        "type": "string",
        "fieldType": "textarea",
        "groupName": "companyinformation",
        "description": "Tailored, concrete AE outreach opener backed by verified signals.",
    },
    {
        "name": "revops_last_enriched_at",
        "label": "Last Enriched At (UTC)",
        "type": "string",
        "fieldType": "text",
        "groupName": "companyinformation",
        "description": "UTC ISO-8601 timestamp of the latest SignalOps enrichment run.",
    },
]

CONTACT_PROPERTIES = [
    {
        "name": "revops_lead_status",
        "label": "RevOps Qualification Status",
        "type": "string",
        "fieldType": "text",
        "groupName": "contactinformation",
        "description": "Automated SignalOps inbound lead qualification status.",
    },
    {
        "name": "revops_routing_queue",
        "label": "RevOps Routing Queue",
        "type": "string",
        "fieldType": "text",
        "groupName": "contactinformation",
        "description": "Assigned GTM routing queue (Enterprise AE, SDR, or Marketing Nurture).",
    },
]


async def ensure_property(
    client: httpx.AsyncClient,
    object_type: str,
    prop_def: dict,
) -> dict:
    url = f"{HUBSPOT_API_BASE}/crm/v3/properties/{object_type}"
    resp = await client.post(url, json=prop_def)
    if resp.status_code in (200, 201):
        return {"object": object_type, "name": prop_def["name"], "status": "created", "http": resp.status_code}
    if resp.status_code == 409:
        return {"object": object_type, "name": prop_def["name"], "status": "already_exists", "http": 409}
    return {
        "object": object_type,
        "name": prop_def["name"],
        "status": "error",
        "http": resp.status_code,
        "detail": resp.text[:300],
    }


async def bootstrap_all() -> list[dict]:
    if not settings.hubspot_access_token:
        raise RuntimeError("HUBSPOT_ACCESS_TOKEN is missing in backend/.env")

    headers = {
        "Authorization": f"Bearer {settings.hubspot_access_token}",
        "Content-Type": "application/json",
    }
    results: list[dict] = []
    async with httpx.AsyncClient(headers=headers, timeout=20.0) as client:
        for prop in COMPANY_PROPERTIES:
            results.append(await ensure_property(client, "companies", prop))
        for prop in CONTACT_PROPERTIES:
            results.append(await ensure_property(client, "contacts", prop))
    return results


async def main() -> None:
    print("Bootstrapping SignalOps custom properties in HubSpot CRM...")
    results = await bootstrap_all()
    errors = 0
    for r in results:
        status = r["status"].upper()
        line = f"  [{status}] {r['object']}.{r['name']} (HTTP {r['http']})"
        if r["status"] == "error":
            errors += 1
            line += f" -> {r.get('detail')}"
        print(line)

    if errors:
        print(f"\nFAILED with {errors} error(s).")
        sys.exit(1)
    print(f"\nSUCCESS: All {len(results)} HubSpot custom properties confirmed/created.")


if __name__ == "__main__":
    asyncio.run(main())

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from scripts.bootstrap_hubspot import COMPANY_PROPERTIES, CONTACT_PROPERTIES  # noqa: E402
from services.gemini_client import _init_gemini_client  # noqa: E402


async def check_hubspot() -> dict:
    if not settings.hubspot_access_token:
        return {"ok": False, "error": "HUBSPOT_ACCESS_TOKEN missing"}

    headers = {"Authorization": f"Bearer {settings.hubspot_access_token}"}
    async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
        comp_resp = await client.get("https://api.hubapi.com/crm/v3/properties/companies")
        cont_resp = await client.get("https://api.hubapi.com/crm/v3/properties/contacts")
        if comp_resp.status_code != 200 or cont_resp.status_code != 200:
            return {
                "ok": False,
                "companies_http": comp_resp.status_code,
                "contacts_http": cont_resp.status_code,
                "detail": comp_resp.text[:200],
            }
        comp_names = {p["name"] for p in comp_resp.json().get("results", [])}
        cont_names = {p["name"] for p in cont_resp.json().get("results", [])}
        expected_comp = {p["name"] for p in COMPANY_PROPERTIES}
        expected_cont = {p["name"] for p in CONTACT_PROPERTIES}
        missing_comp = sorted(expected_comp - comp_names)
        missing_cont = sorted(expected_cont - cont_names)
        return {
            "ok": not missing_comp and not missing_cont,
            "portal_id": settings.hubspot_portal_id,
            "app_base_url": settings.hubspot_app_base_url,
            "company_props_verified": len(expected_comp) - len(missing_comp),
            "contact_props_verified": len(expected_cont) - len(missing_cont),
            "missing_company_props": missing_comp,
            "missing_contact_props": missing_cont,
        }


async def check_gemini() -> dict:
    try:
        rt = await asyncio.to_thread(_init_gemini_client, True)
        return {
            "ok": True,
            "client_mode": rt.mode,
            "model": rt.model,
            "key_prefix": settings.gemini_api_key[:3] + "...",
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


async def check_tavily() -> dict:
    if not settings.tavily_api_key:
        return {"ok": False, "error": "TAVILY_API_KEY missing"}

    payload = {
        "api_key": settings.tavily_api_key,
        "query": '"Kroger" ("Google Cloud" OR "AI strategy" OR "legacy modernization")',
        "search_depth": "basic",
        "max_results": 3,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post("https://api.tavily.com/search", json=payload)
        if resp.status_code != 200:
            return {"ok": False, "http": resp.status_code, "detail": resp.text[:200]}
        data = resp.json()
        results = data.get("results", [])
        return {
            "ok": len(results) > 0,
            "http": resp.status_code,
            "result_count": len(results),
            "sample_url": results[0].get("url") if results else None,
        }


async def check_sec_edgar() -> dict:
    headers = {"User-Agent": settings.sec_user_agent, "Accept": "application/json"}
    async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
        tickers_resp = await client.get("https://www.sec.gov/files/company_tickers.json")
        if tickers_resp.status_code != 200:
            return {"ok": False, "stage": "company_tickers", "http": tickers_resp.status_code}
        tickers = tickers_resp.json()
        match = None
        for entry in tickers.values():
            if entry.get("ticker", "").upper() == "KR" or "KROGER" in entry.get("title", "").upper():
                match = entry
                break
        if not match:
            return {"ok": False, "stage": "lookup", "error": "Kroger not found in company_tickers.json"}

        cik_padded = str(match["cik_str"]).zfill(10)
        sub_resp = await client.get(f"https://data.sec.gov/submissions/CIK{cik_padded}.json")
        facts_resp = await client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_padded}.json")
        if sub_resp.status_code != 200 or facts_resp.status_code != 200:
            return {
                "ok": False,
                "stage": "submissions_or_facts",
                "sub_http": sub_resp.status_code,
                "facts_http": facts_resp.status_code,
            }

        sub = sub_resp.json()
        facts = facts_resp.json()
        us_gaap = facts.get("facts", {}).get("us-gaap", {})
        rev_usd = None
        rev_tag = None
        for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"):
            units = us_gaap.get(tag, {}).get("units", {}).get("USD", [])
            annual = [u for u in units if u.get("form") == "10-K" and u.get("val")]
            if annual:
                annual.sort(key=lambda x: x.get("end", ""), reverse=True)
                rev_usd = annual[0]["val"]
                rev_tag = tag
                break

        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])
        latest_10k_url = None
        for f, acc, doc in zip(forms, accessions, docs):
            if f == "10-K":
                acc_nodash = acc.replace("-", "")
                latest_10k_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik_padded)}/{acc_nodash}/{doc}"
                break

        return {
            "ok": True,
            "company": sub.get("name"),
            "ticker": match.get("ticker"),
            "cik": cik_padded,
            "sic": sub.get("sicDescription"),
            "revenue_usd_billions": round(rev_usd / 1e9, 2) if rev_usd else None,
            "revenue_tag": rev_tag,
            "latest_10k_url": latest_10k_url,
        }


async def check_slack() -> dict:
    if not settings.slack_webhook_url:
        return {"ok": False, "error": "SLACK_WEBHOOK_URL missing"}

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    payload = {
        "text": "SignalOps Phase 1 Connectivity Check — All systems live.",
        "blocks": [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": "SignalOps Smoke Test: Live Connectivity Verified",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": "*Environment:*\nPhase 1 Live Smoke Test"},
                    {"type": "mrkdwn", "text": f"*Timestamp:*\n{now_utc}"},
                    {"type": "mrkdwn", "text": f"*HubSpot Portal:*\n`{settings.hubspot_portal_id}` (NA2)"},
                    {"type": "mrkdwn", "text": "*Status:*\nBlock Kit webhook active"},
                ],
            },
        ],
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(settings.slack_webhook_url, json=payload)
        return {
            "ok": resp.status_code == 200 and resp.text.strip().lower() == "ok",
            "http": resp.status_code,
            "response": resp.text.strip()[:120],
        }


async def main() -> None:
    print("=== SignalOps Phase 1 — 5-Service Live Smoke Test ===\n")
    results = {
        "1_hubspot_na2": await check_hubspot(),
        "2_gemini_aq": await check_gemini(),
        "3_tavily": await check_tavily(),
        "4_sec_edgar_kroger": await check_sec_edgar(),
        "5_slack_block_kit": await check_slack(),
    }
    print(json.dumps(results, indent=2))

    failed = [k for k, v in results.items() if not v.get("ok")]
    if failed:
        print(f"\nSMOKE TEST FAILED: {', '.join(failed)}")
        sys.exit(1)
    print("\nALL 5 LIVE API SMOKE TESTS PASSED.")


if __name__ == "__main__":
    asyncio.run(main())

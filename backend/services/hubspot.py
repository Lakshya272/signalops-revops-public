from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from config import settings
from models import HubSpotSyncResult, ScoreBreakdown, SecFilingData
from services.db import run_store

logger = logging.getLogger(__name__)

HUBSPOT_API_BASE = "https://api.hubapi.com"


def _map_sic_to_hubspot_industry(sic_description: str | None) -> str | None:
    """Map SEC SIC text to standard HubSpot Company industry enumeration keys."""
    if not sic_description:
        return None
    s = sic_description.lower()
    if any(k in s for k in ("grocery", "supermarket", "department store", "retail", "variety store", "merchandise")):
        return "RETAIL"
    if any(k in s for k in ("commercial bank", "national commercial", "state commercial", "savings institution", "bank")):
        return "BANKING"
    if any(k in s for k in ("financial", "investment", "credit", "broker", "securities", "insurance")):
        return "FINANCIAL_SERVICES"
    if any(k in s for k in ("drug store", "pharmaceutical", "medicinal")):
        return "PHARMACEUTICALS"
    if any(k in s for k in ("hospital", "health", "medical", "surgical")):
        return "HOSPITAL_HEALTH_CARE"
    if any(k in s for k in ("trucking", "courier", "freight", "railroad", "air transport", "logistics")):
        return "LOGISTICS_AND_SUPPLY_CHAIN"
    if any(k in s for k in ("software", "computer", "data processing", "semiconductor")):
        return "INFORMATION_TECHNOLOGY_AND_SERVICES"
    if any(k in s for k in ("restaurant", "eating", "food", "beverage")):
        return "FOOD_BEVERAGES"
    return None


def _split_name(full_name: str | None) -> tuple[str, str]:
    if not full_name or not full_name.strip():
        return "", ""
    parts = full_name.strip().split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


async def _search_by_property(
    client: httpx.AsyncClient,
    object_type: str,
    prop_name: str,
    prop_value: str,
) -> str | None:
    url = f"{HUBSPOT_API_BASE}/crm/v3/objects/{object_type}/search"
    body = {
        "filterGroups": [
            {
                "filters": [
                    {
                        "propertyName": prop_name,
                        "operator": "EQ",
                        "value": prop_value,
                    }
                ]
            }
        ],
        "limit": 1,
    }
    resp = await client.post(url, json=body)
    if resp.status_code != 200:
        logger.warning("HubSpot search %s failed (%s): %s", object_type, resp.status_code, resp.text[:200])
        return None
    results = resp.json().get("results", [])
    if results:
        return str(results[0]["id"])
    return None


async def _upsert_company(
    client: httpx.AsyncClient,
    domain: str,
    props: dict[str, Any],
    now_utc: str,
    target_company_id: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """Idempotent Company upsert by exact target ID, HubSpot Search, or SQLite ID cache."""
    existing_id = target_company_id
    if not existing_id:
        existing_id = await _search_by_property(client, "companies", "domain", domain)
    if not existing_id:
        existing_id = await run_store.get_cached_hubspot_id("companies", domain)

    payload_props = dict(props)

    async def _send(target_id: str | None, p: dict[str, Any]) -> httpx.Response:
        if target_id:
            return await client.patch(
                f"{HUBSPOT_API_BASE}/crm/v3/objects/companies/{target_id}",
                json={"properties": p},
            )
        return await client.post(
            f"{HUBSPOT_API_BASE}/crm/v3/objects/companies",
            json={"properties": p},
        )

    resp = await _send(existing_id, payload_props)
    if existing_id and resp.status_code == 404:
        existing_id = None
        resp = await _send(None, payload_props)

    if resp.status_code == 400 and "industry" in payload_props:
        logger.warning("HubSpot rejected industry enum '%s'; retrying without industry.", payload_props["industry"])
        payload_props.pop("industry", None)
        resp = await _send(existing_id, payload_props)

    resp.raise_for_status()
    data = resp.json()
    company_id = str(data.get("id") or existing_id)
    action = "updated" if existing_id else "created"
    await run_store.set_cached_hubspot_id("companies", domain, company_id, now_utc)
    return company_id, action, payload_props


async def _upsert_contact(
    client: httpx.AsyncClient,
    email: str,
    props: dict[str, Any],
    now_utc: str,
) -> tuple[str, str]:
    existing_id = await _search_by_property(client, "contacts", "email", email)
    if not existing_id:
        existing_id = await run_store.get_cached_hubspot_id("contacts", email)

    if existing_id:
        resp = await client.patch(
            f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts/{existing_id}",
            json={"properties": props},
        )
        if resp.status_code == 404:
            existing_id = None
        else:
            resp.raise_for_status()
            await run_store.set_cached_hubspot_id("contacts", email, existing_id, now_utc)
            return existing_id, "updated"

    resp = await client.post(
        f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts",
        json={"properties": props},
    )
    resp.raise_for_status()
    contact_id = str(resp.json()["id"])
    await run_store.set_cached_hubspot_id("contacts", email, contact_id, now_utc)
    return contact_id, "created"


async def _associate_contact_to_company(
    client: httpx.AsyncClient,
    contact_id: str,
    company_id: str,
) -> bool:
    """Associate Contact -> Company using HubSpot CRM Associations v4 default endpoint."""
    url = f"{HUBSPOT_API_BASE}/crm/v4/objects/contacts/{contact_id}/associations/default/companies/{company_id}"
    resp = await client.put(url)
    if resp.status_code in (200, 201, 204):
        return True
    logger.warning("HubSpot association v4 failed (%s): %s", resp.status_code, resp.text[:200])
    return False


async def patch_company_policy_fields(
    *,
    company_id: str | None,
    domain: str,
    score_breakdown: ScoreBreakdown,
) -> tuple[bool, str | None]:
    """Lightweight PATCH of only revops_icp_score, revops_tier, and revops_recommended_play during policy apply."""
    if not settings.hubspot_enabled:
        return True, None

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    headers = {
        "Authorization": f"Bearer {settings.hubspot_access_token}",
        "Content-Type": "application/json",
    }
    props = {
        "revops_icp_score": score_breakdown.total_score,
        "revops_tier": score_breakdown.tier,
        "revops_recommended_play": score_breakdown.recommended_play,
        "revops_last_enriched_at": now_utc,
    }
    try:
        async with httpx.AsyncClient(headers=headers, timeout=12.0) as client:
            target_id = company_id or await _search_by_property(client, "companies", "domain", domain.lower())
            if not target_id:
                target_id = await run_store.get_cached_hubspot_id("companies", domain.lower())
            if not target_id:
                return False, f"Company record not found in HubSpot for {domain}"

            resp = await client.patch(
                f"{HUBSPOT_API_BASE}/crm/v3/objects/companies/{target_id}",
                json={"properties": props},
            )
            resp.raise_for_status()
            return True, None
    except Exception as exc:  # noqa: BLE001
        return False, f"{domain}: {exc}"


async def sync_to_hubspot(
    *,
    company_name: str,
    domain: str,
    sec_data: SecFilingData,
    estimated_revenue_billions: float | None,
    score_breakdown: ScoreBreakdown,
    so_what: str,
    tailored_opener: str,
    contact_name: str | None = None,
    contact_email: str | None = None,
    contact_title: str | None = None,
    is_disqualified: bool = False,
    target_company_id: str | None = None,
) -> HubSpotSyncResult:
    """Idempotently upsert Company (unless fast-gated personal email) and Contact in HubSpot NA2 CRM."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_domain = domain.strip().lower()

    company_props: dict[str, Any] = {
        "name": sec_data.official_name or company_name,
        "domain": clean_domain,
        "revops_icp_score": score_breakdown.total_score,
        "revops_tier": score_breakdown.tier,
        "revops_recommended_play": score_breakdown.recommended_play,
        "revops_signal_summary": so_what[:1000],
        "revops_buying_hook": tailored_opener[:1000],
        "revops_last_enriched_at": now_utc,
    }

    if sec_data.revenue_usd_exact is not None and sec_data.revenue_usd_exact > 0:
        company_props["annualrevenue"] = str(int(sec_data.revenue_usd_exact))
    elif estimated_revenue_billions is not None and estimated_revenue_billions > 0:
        company_props["annualrevenue"] = str(int(round(estimated_revenue_billions * 1_000_000_000)))

    mapped_industry = _map_sic_to_hubspot_industry(sec_data.sic_description)
    if mapped_industry:
        company_props["industry"] = mapped_industry

    contact_props: dict[str, Any] = {}
    if contact_email:
        first, last = _split_name(contact_name)
        lead_status = (
            "Disqualified - Non-ICP"
            if is_disqualified
            else (
                "Qualified - Tier 1 Priority"
                if score_breakdown.tier.startswith("Tier 1")
                else f"Enriched - {score_breakdown.tier}"
            )
        )
        contact_props = {
            "email": contact_email.strip().lower(),
            "revops_lead_status": lead_status,
            "revops_routing_queue": score_breakdown.routing_queue,
        }
        if first:
            contact_props["firstname"] = first
        if last:
            contact_props["lastname"] = last
        if contact_title:
            contact_props["jobtitle"] = contact_title.strip()
        if company_name and not is_disqualified:
            contact_props["company"] = sec_data.official_name or company_name

    should_sync_company = not (is_disqualified and bool(contact_email))

    if not settings.hubspot_enabled:
        return HubSpotSyncResult(
            mode="dry_run",
            company_action="dry_run_upsert" if should_sync_company else "skipped_non_icp",
            contact_action="dry_run_upsert" if contact_email else None,
            properties_written=company_props if should_sync_company else {},
            contact_properties_written=contact_props,
            synced_at=now_utc,
        )

    headers = {
        "Authorization": f"Bearer {settings.hubspot_access_token}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
            company_id: str | None = None
            company_action: str | None = None
            company_url: str | None = None
            written_company_props: dict[str, Any] = {}

            if should_sync_company:
                company_id, company_action, written_company_props = await _upsert_company(
                    client,
                    clean_domain,
                    company_props,
                    now_utc,
                    target_company_id=target_company_id,
                )
                company_url = settings.hubspot_company_url(company_id)
            else:
                company_action = "skipped_non_icp"

            contact_id: str | None = None
            contact_action: str | None = None
            contact_url: str | None = None
            associated = False

            if contact_email:
                contact_id, contact_action = await _upsert_contact(
                    client,
                    contact_email.strip().lower(),
                    contact_props,
                    now_utc,
                )
                contact_url = settings.hubspot_contact_url(contact_id)
                if company_id and contact_id:
                    associated = await _associate_contact_to_company(client, contact_id, company_id)

            return HubSpotSyncResult(
                mode="live",
                company_action=company_action,
                hubspot_company_id=company_id,
                hubspot_company_url=company_url,
                contact_action=contact_action,
                hubspot_contact_id=contact_id,
                hubspot_contact_url=contact_url,
                associated=associated,
                properties_written=written_company_props,
                contact_properties_written=contact_props,
                synced_at=now_utc,
            )
    except Exception as exc:  # noqa: BLE001
        logger.error("HubSpot sync failed for %s: %s", clean_domain, exc)
        return HubSpotSyncResult(
            mode="error",
            properties_written=company_props if should_sync_company else {},
            contact_properties_written=contact_props,
            synced_at=now_utc,
            error=str(exc)[:300],
        )

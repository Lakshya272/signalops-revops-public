from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from config import settings
from models import CollectedWebSource, SecFilingData, SecFilingLink

logger = logging.getLogger(__name__)

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "me.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
    "live.com",
    "msn.com",
    "ymail.com",
}

NON_ICP_TITLE_KEYWORDS = (
    "student",
    "intern",
    "undergraduate",
    "graduate student",
    "phd candidate",
    "masters candidate",
    "freelancer",
    "job seeker",
    "unemployed",
    "bootcamp",
)

KNOWN_TICKER_HINTS: dict[str, str] = {
    "kroger": "KR",
    "kroger.com": "KR",
    "macys": "M",
    "macy": "M",
    "macys.com": "M",
    "truist": "TFC",
    "truist financial": "TFC",
    "truist.com": "TFC",
    "kohls": "KSS",
    "kohl": "KSS",
    "kohls.com": "KSS",
    "albertsons": "ACI",
    "albertsons.com": "ACI",
    "target": "TGT",
    "target.com": "TGT",
    "cvs health": "CVS",
    "cvs": "CVS",
    "cvshealth.com": "CVS",
    "cvs.com": "CVS",
    "walmart": "WMT",
    "walmart.com": "WMT",
    "home depot": "HD",
    "homedepot.com": "HD",
    "jpmorgan": "JPM",
    "jpmorgan chase": "JPM",
    "jpmorganchase.com": "JPM",
    "ups": "UPS",
    "ups.com": "UPS",
    "fedex": "FDX",
    "fedex.com": "FDX",
    "unitedhealth": "UNH",
    "unitedhealthgroup.com": "UNH",
    "costco": "COST",
    "costco.com": "COST",
    "lowes": "LOW",
    "lowes.com": "LOW",
    "walgreens": "WBA",
    "walgreens.com": "WBA",
}

SEC_REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "RevenuesNetOfInterestExpense",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "TotalRevenuesAndOtherIncome",
    "InterestAndDividendIncomeOperating",
)

# Generic vendor SEO brochure & low-signal domains excluded across all enterprise searches
EXCLUDED_NOISE_DOMAINS = {
    "tavily.com",
    "prezi.com",
    "instagram.com",
    "tiktok.com",
    "facebook.com",
    "pinterest.com",
    "mainframemodernization.org",
    "mlogica.com",
    "cisin.com",
    "softwaremodernizationservices.com",
    "10decoders.com",
    "migrateto.net",
    "cvsystems.com",
    "visasponsor.jobs",
    "datainfometrix.com",
    "nubes.consulting",
    "smartitdigital.com",
    "neutrinoautomation.ae",
}

# Common English collocations where short brand words appear as generic nouns/verbs rather than company names
GENERIC_ENGLISH_COLLOCATIONS = (
    r"\btarget\s+(?:users?|audiences?|architectures?|states?|systems?|environments?|instances?|groups?|markets?|dates?|prices?|operating|platforms?)\b",
    r"\b(?:price|sales|revenue|growth|inflation|deployment|migration|cloud|ai)\s+target(?:s|ed|ing)?\b",
    r"\b(?:and|cloud|partners?)\s+target\s+[a-z0-9'’]+\s+(?:last|next|new|with)\b",
    r"\bvisa\s+(?:sponsorship|application|requirements?|free|waiver|holders?|status)\b",
    r"\b(?:without|khong\s+can)\s+(?:a\s+)?visa\b",
    r"\bblock\s+(?:chain|level|storage|size|time)\b",
    r"\bgap\s+(?:analysis|between|in\s+the)\b",
)

CORPORATE_SUFFIX_STOP = {
    "the",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "co",
    "company",
    "companies",
    "llc",
    "ltd",
    "limited",
    "holdings",
    "holding",
    "group",
    "plc",
    "na",
}

SEC_TICKERS_CACHE_FILE = settings.cache_dir / "sec_company_tickers.json"
SEC_CACHE_TTL_SECONDS = 86400  # 24 hours
COLLECTOR_TIMEOUT_SECONDS = 12.0


@dataclass(frozen=True)
class ResolvedEntity:
    raw_name: str
    brand_name: str
    official_name: str
    query_anchor: str
    domain: str
    sec_entry: dict[str, Any] | None


def normalize_domain(domain: str | None, company_name: str, contact_email: str | None = None) -> str:
    """Return a clean lowercase root domain."""
    if domain and domain.strip():
        raw = domain.strip().lower()
        if "://" in raw:
            raw = urlparse(raw).netloc or raw
        raw = raw.split("/")[0].strip()
        if raw.startswith("www."):
            raw = raw[4:]
        return raw

    if contact_email and "@" in contact_email:
        return contact_email.split("@", 1)[1].strip().lower()

    slug = re.sub(r"[^a-z0-9]", "", company_name.lower())
    return f"{slug}.com" if slug else "unknown.com"


def check_inbound_fast_gate(
    contact_email: str | None,
    contact_title: str | None,
    domain: str | None = None,
) -> tuple[bool, str | None]:
    """Fast deterministic non-ICP gate for personal/edu emails and student/intern titles."""
    email_domain = ""
    if contact_email and "@" in contact_email:
        email_domain = contact_email.split("@", 1)[1].strip().lower()

    check_domain = email_domain or (domain or "").strip().lower()

    if check_domain in FREE_EMAIL_DOMAINS:
        return True, f"Personal/free email domain ({check_domain}) fails $1B+ enterprise ICP gate."
    if check_domain.endswith(".edu"):
        return True, f"Academic domain ({check_domain}) fails commercial enterprise ICP gate."

    if contact_title:
        lower_title = contact_title.strip().lower()
        for kw in NON_ICP_TITLE_KEYWORDS:
            if re.search(rf"\b{re.escape(kw)}\b", lower_title):
                return True, f"Non-buyer title ('{contact_title.strip()}') routed to automated nurture."

    return False, None


def _normalize_company_tokens(name: str) -> str:
    cleaned = re.sub(r"['’.,&\-/]", " ", name.lower())
    tokens = [t for t in cleaned.split() if t and t not in CORPORATE_SUFFIX_STOP]
    return " ".join(tokens)


def _pretty_corporate_title(sec_title: str) -> str:
    """Convert SEC uppercase title ('TARGET CORP', 'HOME DEPOT, INC.') into natural corporate casing."""
    cleaned = re.sub(r"\s+/([A-Z]{2})/?$", "", sec_title.strip())
    words = []
    acronyms = {"IBM", "CVS", "UPS", "AMD", "HP", "AT&T", "JPM", "GE", "GM", "US", "USA", "AI", "IT", "N.A."}
    for w in cleaned.split():
        bare = w.strip(",.")
        if bare.upper() in acronyms:
            words.append(w.upper())
        elif bare.upper() == "CORP":
            words.append("Corporation")
        elif bare.upper() == "CO":
            words.append("Company")
        elif bare.upper() == "INC":
            words.append("Inc.")
        else:
            words.append(w.capitalize())
    return " ".join(words)


def _derive_brand_name(raw_name: str, sec_title: str | None) -> str:
    """Derive clean properly capitalized human brand name ('target' -> 'Target', 'costco' -> 'Costco')."""
    raw = raw_name.strip()
    if raw and not raw.islower() and len(raw) > 3:
        # User already supplied proper casing (e.g., "Macy's", "Home Depot", "CVS Health")
        return raw
    if sec_title:
        pretty = _pretty_corporate_title(sec_title)
        tokens = [
            t.strip(",.")
            for t in pretty.split()
            if t.strip(",.").lower() not in CORPORATE_SUFFIX_STOP
        ]
        # Collapse multi-word legal extras like "Costco Wholesale" -> "Costco" when user typed 1 word
        if raw and len(raw.split()) == 1 and tokens:
            first = tokens[0]
            if first.lower().startswith(raw.lower()[:4]):
                return first
        if tokens:
            return " ".join(tokens[:3])
    return raw.title() if raw else "Enterprise Account"


async def _load_sec_tickers(client: httpx.AsyncClient) -> dict[str, Any]:
    """Fetch and cache SEC company_tickers.json with a 24h local TTL."""
    if SEC_TICKERS_CACHE_FILE.exists():
        age = time.time() - SEC_TICKERS_CACHE_FILE.stat().st_mtime
        if age < SEC_CACHE_TTL_SECONDS:
            try:
                return json.loads(SEC_TICKERS_CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass

    resp = await client.get("https://www.sec.gov/files/company_tickers.json")
    resp.raise_for_status()
    data = resp.json()
    try:
        SEC_TICKERS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        SEC_TICKERS_CACHE_FILE.write_text(json.dumps(data), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to cache SEC company_tickers.json: %s", exc)
    return data


def _match_sec_company(
    tickers_data: dict[str, Any],
    company_name: str,
    domain: str,
) -> dict[str, Any] | None:
    norm_query = _normalize_company_tokens(company_name)
    raw_lower = re.sub(r"['’.,]", "", company_name.lower()).strip()
    dom_lower = domain.lower().strip()
    dom_stem = dom_lower.split(".")[0] if "." in dom_lower else dom_lower

    hint_ticker = (
        KNOWN_TICKER_HINTS.get(dom_lower)
        or KNOWN_TICKER_HINTS.get(raw_lower)
        or KNOWN_TICKER_HINTS.get(norm_query)
    )
    if hint_ticker:
        for entry in tickers_data.values():
            if str(entry.get("ticker", "")).upper() == hint_ticker:
                return entry

    if len(company_name.strip()) <= 5 and company_name.strip().isalpha() and company_name.strip().isupper():
        q_upper = company_name.strip().upper()
        for entry in tickers_data.values():
            if str(entry.get("ticker", "")).upper() == q_upper:
                return entry

    candidates: list[tuple[int, dict[str, Any]]] = []
    for entry in tickers_data.values():
        title = str(entry.get("title", ""))
        norm_title = _normalize_company_tokens(title)
        if not norm_title:
            continue
        if norm_title == norm_query or (dom_stem and len(dom_stem) >= 4 and norm_title == dom_stem):
            return entry
        if norm_query and norm_title.startswith(norm_query + " "):
            candidates.append((1, entry))
        elif norm_query and len(norm_query) >= 4 and norm_query in norm_title.split():
            candidates.append((2, entry))
        elif norm_query and len(norm_query) >= 5 and norm_query in norm_title:
            candidates.append((3, entry))

    if candidates:
        candidates.sort(key=lambda pair: (pair[0], len(str(pair[1].get("title", "")))))
        return candidates[0][1]

    return None


async def resolve_entity_identity(company_name: str, domain: str) -> ResolvedEntity:
    """Resolve canonical corporate identity BEFORE web search to disambiguate single-word English brands (Target, Visa, Gap, Block)."""
    headers = {"User-Agent": settings.sec_user_agent, "Accept": "application/json"}
    sec_entry: dict[str, Any] | None = None
    try:
        async with httpx.AsyncClient(headers=headers, timeout=6.0) as client:
            tickers_data = await _load_sec_tickers(client)
            sec_entry = _match_sec_company(tickers_data, company_name, domain)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Local SEC ticker resolution skipped: %s", exc)

    sec_title = str(sec_entry.get("title", "")) if sec_entry else None
    brand = _derive_brand_name(company_name, sec_title)
    official = _pretty_corporate_title(sec_title) if sec_title else brand

    # Generalized disambiguation rule: single-word short brands (<= 6 chars: Target, Visa, Gap, Block, Ford, Box, Delta)
    # anchor infrastructure searches with their full legal corporate name so common English words never hijack search results.
    brand_words = brand.split()
    if len(brand_words) == 1 and len(brand_words[0]) <= 6 and official.lower() != brand.lower():
        anchor = official
    else:
        anchor = brand

    return ResolvedEntity(
        raw_name=company_name,
        brand_name=brand,
        official_name=official,
        query_anchor=anchor,
        domain=domain.lower().strip(),
        sec_entry=sec_entry,
    )


def is_source_about_company(
    title: str,
    snippet: str,
    url: str,
    entity: ResolvedEntity,
) -> bool:
    """Generalized entity-relevance & anti-spam validator across arbitrary companies."""
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]

    if host in EXCLUDED_NOISE_DOMAINS or any(host.endswith("." + d) for d in EXCLUDED_NOISE_DOMAINS):
        return False

    # First-party corporate domain (e.g., corporate.target.com, tech.target.com, walmart.com)
    # Strict dot boundary ensures techtarget.com != target.com
    dom = entity.domain
    if dom and (host == dom or host.endswith("." + dom)):
        return True

    # Drop non-English CJK / Vietnamese credit-card / proxy spam pages
    non_ascii_count = sum(1 for ch in title if ord(ch) > 127)
    if title and (non_ascii_count / max(len(title), 1)) > 0.20:
        return False

    # Reject articles where ANOTHER company hires/names/taps a "former <Brand> exec"
    brand_escaped = re.escape(entity.brand_name)
    if re.search(
        rf"\b(?:hires?|hired|taps?|tapped|names?|named|appoints?|appointed)\s+(?:former\s+|ex-)?{brand_escaped}(?:'s|’s)?\s+(?:exec|executive|leader|vp|svp|evp|cto|cio|cdo|chief)",
        f"{title} {snippet[:220]}",
        flags=re.IGNORECASE,
    ):
        return False
    if re.search(rf"\b(?:former|ex-)\s*{brand_escaped}\b", title, flags=re.IGNORECASE):
        return False

    combined = f"{title} {snippet}"
    scrubbed = combined
    for pat in GENERIC_ENGLISH_COLLOCATIONS:
        scrubbed = re.sub(pat, " ", scrubbed, flags=re.IGNORECASE)

    title_and_url = f"{title} {url}"
    for pat in GENERIC_ENGLISH_COLLOCATIONS:
        title_and_url = re.sub(pat, " ", title_and_url, flags=re.IGNORECASE)

    tokens = [t for t in _normalize_company_tokens(entity.brand_name).split() if len(t) >= 3]
    dom_stem = dom.split(".")[0] if dom and "." in dom else dom

    # Require target entity presence in headline, URL slug, or opening lead sentence (prevents generic SEO blogs & competitor articles)
    # Use strict boundary check for domain so "target.com" NEVER matches "techtarget.com"
    lead_window = f"{title_and_url} {scrubbed[:200]}"
    if dom and re.search(rf"(?:^|[/\s@(:]){re.escape(dom)}(?:[/\s?#:),]|$)", lead_window.lower()):
        return True
    if entity.official_name and len(entity.official_name) >= 5 and entity.official_name.lower() in lead_window.lower():
        return True

    if not tokens:
        return True

    # Single short word brand (Target, Visa, Block, Gap, Box, Ford): require capitalized Proper Noun in headline or URL slug
    if len(tokens) == 1 and len(tokens[0]) <= 7:
        proper = re.escape(tokens[0].capitalize())
        upper = re.escape(tokens[0].upper())
        in_title = bool(re.search(rf"\b(?:{proper}|{upper})(?:'s|’s|\s+Corp|\s+Inc)?\b", title))
        in_url_slug = bool(
            dom_stem
            and len(dom_stem) >= 4
            and re.search(rf"(?:^|[/\-_]){re.escape(dom_stem)}(?:[/\-_.]|$)", urlparse(url).path.lower())
        )
        if not (in_title or in_url_slug):
            return False
        return bool(re.search(rf"\b(?:{proper}|{upper})(?:'s|’s|\s+Corp|\s+Inc)?\b", scrubbed))

    return any(re.search(rf"\b{re.escape(t)}\b", lead_window, flags=re.IGNORECASE) for t in tokens)


def _is_full_year_period(row: dict[str, Any]) -> bool:
    """Verify an XBRL 10-K fact covers a ~12-month fiscal year (330-385 days), rejecting 90-day Q4 footnote rows."""
    start_s = row.get("start")
    end_s = row.get("end")
    if not start_s or not end_s:
        return False
    try:
        from datetime import date as _date

        d_start = _date.fromisoformat(str(start_s)[:10])
        d_end = _date.fromisoformat(str(end_s)[:10])
        days = (d_end - d_start).days
        return 330 <= days <= 385
    except ValueError:
        return False


def _extract_latest_annual_revenue(facts_json: dict[str, Any]) -> tuple[float | None, int | None, str | None, str | None]:
    """Select the most recent consolidated full-year 10-K revenue across ALL US-GAAP revenue tags."""
    us_gaap = facts_json.get("facts", {}).get("us-gaap", {})
    candidates: list[tuple[str, int, dict[str, Any], str]] = []

    for tag in SEC_REVENUE_TAGS:
        units = us_gaap.get(tag, {}).get("units", {}).get("USD", [])
        if not units:
            continue
        fy_rows = [
            u
            for u in units
            if u.get("form") in ("10-K", "10-K/A")
            and u.get("val")
            and int(u.get("val", 0)) > 0
            and _is_full_year_period(u)
        ]
        if not fy_rows:
            fy_rows = [
                u
                for u in units
                if u.get("form") in ("10-K", "10-K/A")
                and u.get("val")
                and int(u.get("val", 0)) > 0
                and (u.get("fp") == "FY" or not str(u.get("frame", "")).endswith(("Q1", "Q2", "Q3", "Q4")))
            ]
        if fy_rows:
            fy_rows.sort(key=lambda r: (str(r.get("end", "")), int(r.get("val", 0))), reverse=True)
            best_for_tag = fy_rows[0]
            end_str = str(best_for_tag.get("end", ""))
            year_key = end_str[:4]
            candidates.append((year_key, int(best_for_tag["val"]), best_for_tag, tag))

    if not candidates:
        return None, None, None, None

    # Pick newest fiscal year across ALL tags, breaking same-year ties by largest consolidated top-line USD value
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _, val_int, best, winning_tag = candidates[0]
    return round(val_int / 1e9, 2), val_int, best.get("end"), winning_tag


async def collect_sec_edgar(entity: ResolvedEntity) -> SecFilingData:
    """Query SEC EDGAR submissions & XBRL companyfacts using pre-resolved SEC entity."""
    if not entity.sec_entry:
        return SecFilingData(
            matched=False,
            note="No matching US public SEC filer found (private or non-US entity fallback).",
        )

    headers = {
        "User-Agent": settings.sec_user_agent,
        "Accept": "application/json",
    }
    try:
        cik_int = int(entity.sec_entry["cik_str"])
        cik_padded = str(cik_int).zfill(10)

        async with httpx.AsyncClient(headers=headers, timeout=COLLECTOR_TIMEOUT_SECONDS) as client:
            sub_coro = client.get(f"https://data.sec.gov/submissions/CIK{cik_padded}.json")
            facts_coro = client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_padded}.json")
            sub_resp, facts_resp = await asyncio.gather(sub_coro, facts_coro, return_exceptions=True)

        sub_json: dict[str, Any] = {}
        if isinstance(sub_resp, httpx.Response) and sub_resp.status_code == 200:
            sub_json = sub_resp.json()

        facts_json: dict[str, Any] = {}
        if isinstance(facts_resp, httpx.Response) and facts_resp.status_code == 200:
            facts_json = facts_resp.json()

        rev_b, rev_exact, rev_end, rev_tag = _extract_latest_annual_revenue(facts_json)

        recent = sub_json.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        primary_descs = recent.get("primaryDocDescription", [])

        latest_10k_url = None
        latest_10k_date = None
        filing_links: list[SecFilingLink] = []
        eight_k_count = 0

        for form, fdate, acc, doc, desc in zip(forms, dates, accessions, primary_docs, primary_descs):
            if not acc or not doc:
                continue
            acc_nodash = acc.replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
            if form == "10-K" and not latest_10k_url:
                latest_10k_url = url
                latest_10k_date = fdate
                filing_links.append(
                    SecFilingLink(
                        form="10-K",
                        filing_date=fdate,
                        url=url,
                        description=desc or "Annual Report (Form 10-K)",
                    )
                )
            elif form == "8-K" and eight_k_count < 2:
                eight_k_count += 1
                filing_links.append(
                    SecFilingLink(
                        form="8-K",
                        filing_date=fdate,
                        url=url,
                        description=desc or "Current Report (Form 8-K)",
                    )
                )
            if latest_10k_url and eight_k_count >= 2:
                break

        return SecFilingData(
            matched=True,
            cik=cik_padded,
            official_name=sub_json.get("name") or entity.sec_entry.get("title"),
            ticker=str(entity.sec_entry.get("ticker", "")).upper() or None,
            sic_description=sub_json.get("sicDescription"),
            revenue_usd_billions=rev_b,
            revenue_usd_exact=rev_exact,
            revenue_period_end=rev_end,
            revenue_tag=rev_tag,
            latest_10k_url=latest_10k_url,
            latest_10k_date=latest_10k_date,
            recent_filings=filing_links,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("SEC EDGAR collector failed gracefully for %s: %s", entity.raw_name, exc)
        return SecFilingData(matched=False, note=f"SEC EDGAR unavailable: {type(exc).__name__}")


async def _run_tavily_query(
    client: httpx.AsyncClient,
    bucket: str,
    query: str,
    entity: ResolvedEntity,
    *,
    time_range: str | None = None,
) -> list[CollectedWebSource]:
    if not settings.tavily_api_key:
        return []

    payload: dict[str, Any] = {
        "api_key": settings.tavily_api_key,
        "query": query,
        "search_depth": "basic",
        "max_results": 6,
    }
    if time_range:
        payload["time_range"] = time_range

    try:
        resp = await client.post("https://api.tavily.com/search", json=payload)
        if resp.status_code != 200:
            logger.warning("Tavily HTTP %s for bucket=%s", resp.status_code, bucket)
            return []
        data = resp.json()
        sources: list[CollectedWebSource] = []
        for item in data.get("results", []):
            url = (item.get("url") or "").strip()
            if not url:
                continue
            title = (item.get("title") or "").strip()
            raw_snippet = (item.get("content") or "").strip()[:560]
            if not is_source_about_company(title, raw_snippet, url, entity):
                continue
            dom = urlparse(url).netloc.lower()
            if dom.startswith("www."):
                dom = dom[4:]
            pub_date = item.get("published_date")
            snippet = f"[Published: {pub_date}] {raw_snippet}" if pub_date else raw_snippet
            sources.append(
                CollectedWebSource(
                    bucket=bucket,
                    title=title or dom or "Web Result",
                    url=url,
                    domain=dom,
                    snippet=snippet[:600],
                    published_date=pub_date,
                )
            )
        return sources
    except Exception as exc:  # noqa: BLE001
        logger.warning("Tavily query failed gracefully (bucket=%s): %s", bucket, exc)
        return []


async def _run_tavily_with_fallback(
    client: httpx.AsyncClient,
    bucket: str,
    primary_query: str,
    entity: ResolvedEntity,
    *,
    time_range: str | None = None,
    fallback_query: str | None = None,
) -> list[CollectedWebSource]:
    """Run primary Tavily query; if recency filter returns <2 company-verified results, supplement without time_range."""
    primary = await _run_tavily_query(client, bucket, primary_query, entity, time_range=time_range)
    if len(primary) >= 2 or (time_range is None and not fallback_query):
        return primary

    fb_q = fallback_query or primary_query
    secondary = await _run_tavily_query(client, bucket, fb_q, entity, time_range=None)
    seen = {s.url for s in primary}
    merged = list(primary)
    for item in secondary:
        if item.url not in seen:
            seen.add(item.url)
            merged.append(item)
    return merged


async def collect_tavily_signals(entity: ResolvedEntity) -> tuple[list[CollectedWebSource], int]:
    """Run 4 focused parallel semantic Tavily queries using disambiguated corporate anchor and balanced round-robin merge."""
    if not settings.tavily_api_key:
        return [], 0

    brand = entity.brand_name
    anchor = entity.query_anchor
    is_short_ambiguous = (
        len(brand.split()) == 1
        and len(brand) <= 6
        and anchor.lower() != brand.lower()
    )
    subject = anchor if is_short_ambiguous else f'"{brand}"'
    gcp_query = (
        f'{anchor} "Google Cloud" BigQuery "Vertex AI"'
        if is_short_ambiguous
        else f'"{brand}" "Google Cloud" BigQuery "Vertex AI"'
    )

    queries = [
        # 1. Executive & AI Leadership Buying Window (recency-first + sitting CTO/CIO/CAIO fallback)
        (
            "exec_trigger",
            f'{subject} CTO CIO "Chief AI Officer" AI strategy executive',
            "year",
            f'{subject} "Chief Technology Officer" "Chief Information Officer" "Chief AI Officer" AI',
        ),
        # 2. Direct Google Cloud / GCP Footprint
        (
            "gcp_cloud",
            gcp_query,
            None,
            f'"{brand}" "Google Cloud"' if not is_short_ambiguous else None,
        ),
        # 3. Recent Enterprise AI, Gemini & Agentic AI Deployments
        (
            "ai_initiative",
            f'{subject} Gemini "Vertex AI" "generative AI" "agentic AI"',
            "year",
            f'{subject} "generative AI" Gemini AI platform deployment',
        ),
        # 4. Core Legacy Systems, Mainframe, SAP & Cloud Migration Footprint
        (
            "legacy_debt",
            f'{subject} mainframe COBOL SAP "legacy modernization" "cloud migration"',
            None,
            None,
        ),
    ]

    async with httpx.AsyncClient(timeout=COLLECTOR_TIMEOUT_SECONDS) as client:
        batches = await asyncio.gather(
            *[
                _run_tavily_with_fallback(
                    client,
                    bucket,
                    q,
                    entity,
                    time_range=tr,
                    fallback_query=fb,
                )
                for bucket, q, tr, fb in queries
            ],
            return_exceptions=True,
        )

    # Interleave results round-robin across all 4 buckets so NO bucket ever gets starved by prompt slicing!
    valid_batches: list[list[CollectedWebSource]] = [
        b for b in batches if isinstance(b, list)
    ]
    seen_urls: set[str] = set()
    interleaved: list[CollectedWebSource] = []
    max_len = max((len(b) for b in valid_batches), default=0)

    for i in range(max_len):
        for batch in valid_batches:
            if i < len(batch):
                src = batch[i]
                if src.url not in seen_urls:
                    seen_urls.add(src.url)
                    interleaved.append(src)

    return interleaved, len(queries)


async def collect_all_sources(
    company_name: str,
    domain: str,
) -> tuple[ResolvedEntity, SecFilingData, list[CollectedWebSource], int, int]:
    """Resolve disambiguated entity identity first, then run SEC EDGAR and 4x Tavily concurrently."""
    t0 = time.perf_counter()
    entity = await resolve_entity_identity(company_name, domain)

    sec_task = asyncio.wait_for(collect_sec_edgar(entity), timeout=COLLECTOR_TIMEOUT_SECONDS + 2)
    tavily_task = asyncio.wait_for(collect_tavily_signals(entity), timeout=COLLECTOR_TIMEOUT_SECONDS + 2)

    sec_res, tavily_res = await asyncio.gather(sec_task, tavily_task, return_exceptions=True)

    sec_data = (
        sec_res
        if isinstance(sec_res, SecFilingData)
        else SecFilingData(matched=False, note="SEC EDGAR timed out")
    )
    if isinstance(tavily_res, tuple) and len(tavily_res) == 2:
        web_sources, tavily_queries = tavily_res
    else:
        web_sources, tavily_queries = [], 0

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return entity, sec_data, web_sources, tavily_queries, elapsed_ms

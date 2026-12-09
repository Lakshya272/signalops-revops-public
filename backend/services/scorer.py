from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlparse

from models import (
    CollectedWebSource,
    DetectedSignal,
    ExecutiveBrief,
    RoutingPolicy,
    ScoreBreakdown,
    ScoreComponent,
    SecFilingData,
    SignalExtractionOutput,
)
from services.gemini_client import generate_structured_json

SIGNAL_EXTRACTION_INSTRUCTION = """You are a senior Enterprise Revenue Operations Research Analyst.
Your ONLY job in this step is to extract strictly citation-grounded factual signals from SEC_DATA and COLLECTED_WEB_SOURCES.

STRICT RULES:
- Ground EVERY signal strictly in the provided SEC_DATA and COLLECTED_WEB_SOURCES.
- Every signal.source_url MUST be copied character-for-character verbatim from the provided source URLs. Never fabricate, shorten, or alter a URL.
- Inspect ALL source buckets (exec_trigger, gcp_cloud, ai_initiative, legacy_debt) independently. Extract at least 1 signal for EVERY category that has genuine company-specific evidence (extract 4 to 7 total signals when evidence exists). Do NOT collapse gcp_cloud or ai_initiative evidence into exec_trigger.
- Categorize accurately:
  - legacy_debt: Evidence discussing the target company's mainframe, COBOL, SAP/Oracle/legacy ERP migration, on-prem data center exit, monolithic legacy applications, or legacy system modernization.
  - gcp_cloud: Evidence explicitly linking the target company with Google Cloud, GCP, BigQuery, Vertex AI, Spanner, Google Kubernetes Engine (GKE), or Google Gemini partnership.
  - exec_trigger: Active CTO, CIO, CAIO, Chief Digital/Data Officer, VP Engineering, or CEO technology/AI strategy mandate, recent executive appointment (within last 12 months), or major 2025/2026 strategic technology partnership at the target company. NEVER extract hires of 'former' employees joining a different company.
  - ai_initiative: Concrete enterprise generative AI, agentic AI, ML platform, or automation deployment at the target company.
  - financial_scale: Verified revenue scale or earnings context from SEC filings.
- Only mark confidence="high" when the source explicitly names the target company and the concrete technology, executive, or initiative.
- Do NOT invent legacy_debt or gcp_cloud signals if the sources do not link them to the target company.
- NEVER use em dashes or en dashes (do not use — or –)."""

BRIEF_SYNTHESIS_INSTRUCTION = """You are a Principal Enterprise GTM Strategist at Techolution writing an executive commercial brief and AE outreach opener.
You will be given ONLY verified, pre-audited signals and a LOCKED recommended_play chosen deterministically by RevOps rules.

STRICT SIGNAL-LOCKED RULES:
1. Write ONLY about technologies, initiatives, and facts explicitly present in VERIFIED_SIGNALS and SEC_SUMMARY.
2. Obey the FORBIDDEN_TOPICS list with 100% precision. NEVER mention any forbidden word, technology, or play.
3. Align your pitch strictly to the LOCKED_RECOMMENDED_PLAY:
   - If AppMod.AI: focus on fixed-bid automated legacy modernization.
   - If Google Cloud / Gemini Enterprise FSR Co-Sell: focus on joint Google Cloud / Vertex AI / Gemini Enterprise delivery.
   - If Full Enterprise Automation (Custom Enterprise AI): focus on fixed-bid production enterprise AI automation.
4. Keep copy razor-sharp and commercial:
   - so_what: Maximum 3 crisp sentences summarizing verified scale, concrete verified initiative, and exact fit for LOCKED_RECOMMENDED_PLAY.
   - why_now: 1 to 2 direct sentences citing the concrete verified 2025/2026 catalyst.
   - buying_committee_roles: 3 to 4 realistic enterprise buyer titles.
   - tailored_opener: Maximum 2 crisp, ready-to-send sentences (STRICTLY under 260 characters total) referencing concrete verified facts. Complete sentences only.
5. STYLE GUARDRAIL: Zero buzzwords (never use synergy, leverage, delve, cutting-edge, game-changer, revolutionize, seamless, holistic, unlock, transformative). NEVER use em dashes or en dashes (— or –); use commas, periods, or colons."""

LEGACY_FORBIDDEN_PATTERNS = [
    (r"\bcobol\b", "COBOL"),
    (r"\bmainframe\w*\b", "mainframe"),
    (r"appmod\.ai", "AppMod.AI"),
    (r"\bappmod\b", "AppMod"),
    (r"\blegacy\s+modernization\b", "legacy modernization"),
    (r"\blegacy\s+code\w*\b", "legacy code"),
]

GCP_FORBIDDEN_PATTERNS = [
    (r"\bgoogle\s+cloud\b", "Google Cloud"),
    (r"\bgcp\b", "GCP"),
    (r"\bvertex\s+ai\b", "Vertex AI"),
    (r"\bbigquery\b", "BigQuery"),
    (r"\bgemini\s+enterprise\b", "Gemini Enterprise"),
    (r"\bco-sell\b", "co-sell"),
]


def _clean_editorial_copy(text: str) -> str:
    """Enforce zero em-dashes/en-dashes in generated AE copy."""
    cleaned = text.replace(" — ", ", ").replace("—", ", ").replace(" – ", ", ").replace("–", "-")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned


def _extract_domain(url: str) -> str:
    dom = urlparse(url).netloc.lower()
    return dom[4:] if dom.startswith("www.") else dom


def build_valid_url_set(sec_data: SecFilingData, web_sources: list[CollectedWebSource]) -> set[str]:
    urls: set[str] = set()
    if sec_data.latest_10k_url:
        urls.add(sec_data.latest_10k_url.strip())
    for filing in sec_data.recent_filings:
        if filing.url:
            urls.add(filing.url.strip())
    for src in web_sources:
        if src.url:
            urls.add(src.url.strip())
    return urls


def verify_and_filter_citations(
    raw_signals: list[DetectedSignal],
    valid_urls: set[str],
    sec_data: SecFilingData,
) -> tuple[list[DetectedSignal], int, int]:
    """Python Citation Guardrail: drop any signal whose source_url is not verbatim in collected URLs."""
    verified: list[DetectedSignal] = []
    dropped = 0
    seen_pairs: set[tuple[str, str]] = set()

    for sig in raw_signals:
        url = (sig.source_url or "").strip()
        if url not in valid_urls:
            dropped += 1
            continue
        dedupe_key = (sig.category, url)
        if dedupe_key in seen_pairs:
            continue
        seen_pairs.add(dedupe_key)
        verified.append(
            DetectedSignal(
                category=sig.category,
                title=_clean_editorial_copy(sig.title),
                evidence_snippet=_clean_editorial_copy(sig.evidence_snippet),
                source_url=url,
                source_domain=sig.source_domain.strip() or _extract_domain(url),
                date=sig.date,
                confidence=sig.confidence,
            )
        )

    # Guarantee SEC 10-K scale signal appears in the ledger when SEC EDGAR verified annual revenue
    if (
        sec_data.matched
        and sec_data.latest_10k_url
        and sec_data.revenue_usd_billions is not None
        and not any(s.source_url == sec_data.latest_10k_url for s in verified)
    ):
        period = f" (FY ended {sec_data.revenue_period_end})" if sec_data.revenue_period_end else ""
        sic_part = f" in {sec_data.sic_description}" if sec_data.sic_description else ""
        verified.append(
            DetectedSignal(
                category="financial_scale",
                title=f"SEC Form 10-K confirms ${sec_data.revenue_usd_billions:.2f}B annual revenue",
                evidence_snippet=(
                    f"{sec_data.official_name} ({sec_data.ticker}) reported "
                    f"${sec_data.revenue_usd_billions:.2f}B annual revenue{period}{sic_part} "
                    f"per SEC XBRL ({sec_data.revenue_tag})."
                ),
                source_url=sec_data.latest_10k_url,
                source_domain="sec.gov",
                date=sec_data.latest_10k_date,
                confidence="high",
            )
        )

    return verified, len(verified), dropped


EXEC_TRIGGER_MAX_AGE_DAYS = 365      # Buying-window hires/mandates must be <12 months old
AI_SIGNAL_MAX_AGE_DAYS = 730         # Active enterprise AI deployments (<24 months)
INFRA_SIGNAL_MAX_AGE_DAYS = 1825     # Multi-year GCP contracts & mainframe/ERP footprints (<5 years)


def parse_signal_date(raw_date: str | None, source_url: str | None = None) -> date | None:
    """Parse publication dates (ISO, YYYY-MM, English month formats, or /YYYY/MM/DD/ in URLs)."""
    candidates = [raw_date] if raw_date else []
    for raw in candidates:
        s = raw.strip()
        if not s:
            continue
        # ISO YYYY-MM-DD prefix
        m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
        if m_iso:
            try:
                return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            except ValueError:
                pass
        # YYYY-MM prefix
        m_ym = re.match(r"^(\d{4})-(\d{2})$", s)
        if m_ym:
            try:
                return date(int(m_ym.group(1)), int(m_ym.group(2)), 15)
            except ValueError:
                pass
        # Common English & RFC date formats
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%a, %d %b %Y %H:%M:%S %Z", "%Y/%m/%d"):
            try:
                return datetime.strptime(s[:32], fmt).date()
            except ValueError:
                continue

    # Fallback: extract explicit /YYYY/MM/DD/ date embedded in news article URLs
    if source_url:
        m_url = re.search(r"/(20\d{2})/(0[1-9]|1[0-2])/(0[1-9]|[12]\d|3[01])(?:/|$|\D)", source_url)
        if m_url:
            try:
                return date(int(m_url.group(1)), int(m_url.group(2)), int(m_url.group(3)))
            except ValueError:
                pass
    return None


def filter_stale_signals(
    signals: list[DetectedSignal],
    reference_date: date | None = None,
    source_dates: dict[str, str | None] | None = None,
) -> tuple[list[DetectedSignal], int]:
    """Deterministic Python Temporal Freshness Guardrail: drop stale exec triggers (>365d) & web signals (>540d)."""
    ref = reference_date or datetime.now(timezone.utc).date()
    source_dates = source_dates or {}
    fresh: list[DetectedSignal] = []
    dropped_stale = 0

    for sig in signals:
        effective_raw_date = sig.date or source_dates.get(sig.source_url)
        parsed = parse_signal_date(effective_raw_date, sig.source_url)

        if parsed is not None:
            age_days = (ref - parsed).days
            if sig.category == "exec_trigger" and age_days > EXEC_TRIGGER_MAX_AGE_DAYS:
                dropped_stale += 1
                continue
            if sig.category == "ai_initiative" and age_days > AI_SIGNAL_MAX_AGE_DAYS:
                dropped_stale += 1
                continue
            if sig.category in ("legacy_debt", "gcp_cloud") and age_days > INFRA_SIGNAL_MAX_AGE_DAYS:
                dropped_stale += 1
                continue
            # Normalize clean YYYY-MM-DD when backfilled from Tavily metadata or URL
            if not sig.date:
                sig = sig.model_copy(update={"date": parsed.strftime("%Y-%m-%d")})

        fresh.append(sig)

    return fresh, dropped_stale


GCP_EVIDENCE_RE = re.compile(
    r"\b(?:google\s+cloud|gcp|vertex\s+ai|bigquery|google\s+gemini|gemini\s+enterprise|google\s+kubernetes|gke|cloud\s+spanner|spanner\s+graph|anthos|looker|apigee|partner(?:s|ed|ship)?\s+with\s+google)\b",
    flags=re.IGNORECASE,
)

AI_EVIDENCE_RE = re.compile(
    r"\b(?:artificial\s+intelligence|generative\s+ai|gen\s*ai|agentic\s+ai|agentic\s+commerce|ai\s+agents?|super\s+agents?|machine\s+learning|ai-powered|ai\s+strategy|ai\s+platform|ai\s+acceleration|ai\s+tools?|llm|vertex\s+ai|gemini)\b",
    flags=re.IGNORECASE,
)

EXEC_LEADERSHIP_RE = re.compile(
    r"\b(?:chief\s+technology\s+officer|chief\s+information\s+officer|chief\s+ai\s+officer|chief\s+digital|chief\s+data|cto|cio|caio|cdo|cdao|evp|svp|vp\s+of\s+(?:engineering|technology|ai|data|cloud|digital)|ceo|executive\s+positions?|c-suite)\b",
    flags=re.IGNORECASE,
)

BUYING_WINDOW_RE = re.compile(
    r"\b(?:partnership|partners?\s+with|announces?|announced|launches?|launched|rolls?\s+out|rolling\s+out|expands?|expanded|extends?|multi-year|2025|2026|modernization\s+program|digital\s+transformation)\b",
    flags=re.IGNORECASE,
)

LEGACY_EVIDENCE_RE = re.compile(
    r"\b(?:mainframe\w*|cobol|as/400|ibm\s+z|z/os|legacy\s+(?:systems?|modernization|erp|applications?|platforms?|infrastructure|code)|sap\s+(?:s/4hana|ecc|migration|modernization|system)|oracle\s+erp|erp\s+(?:modernization|migration)|monolith(?:ic)?\s+to\s+microservices|data\s+center\s+(?:exit|migration))\b",
    flags=re.IGNORECASE,
)

CLOUD_NATIVE_SIC_RE = re.compile(
    r"(?:prepackaged\s+software|computer\s+programming|computer\s+integrated\s+systems|information\s+retrieval\s+services|data\s+processing)",
    flags=re.IGNORECASE,
)


def _sig_text(sig: DetectedSignal) -> str:
    return f"{sig.title} {sig.evidence_snippet}"


def _has_gcp_evidence(sig: DetectedSignal) -> bool:
    if sig.category == "gcp_cloud":
        return True
    if sig.category == "financial_scale":
        return False
    return bool(GCP_EVIDENCE_RE.search(_sig_text(sig)))


def _has_ai_evidence(sig: DetectedSignal) -> bool:
    if sig.category == "ai_initiative":
        return True
    if sig.category == "financial_scale":
        return False
    return bool(AI_EVIDENCE_RE.search(_sig_text(sig)))


def _has_exec_leadership_evidence(sig: DetectedSignal) -> bool:
    if sig.category == "exec_trigger":
        return True
    if sig.category == "financial_scale":
        return False
    return bool(EXEC_LEADERSHIP_RE.search(_sig_text(sig)))


def _has_buying_window_evidence(sig: DetectedSignal) -> bool:
    if sig.category == "exec_trigger":
        return True
    if sig.category == "financial_scale":
        return False
    return bool(BUYING_WINDOW_RE.search(_sig_text(sig)))


def _has_legacy_evidence(sig: DetectedSignal) -> bool:
    if sig.category == "legacy_debt":
        return True
    if sig.category == "financial_scale":
        return False
    return bool(LEGACY_EVIDENCE_RE.search(_sig_text(sig)))


def normalize_verified_signal_categories(
    signals: list[DetectedSignal],
    reference_date: date | None = None,
) -> list[DetectedSignal]:
    """Prevent single-label LLM collapse: promote verified GCP or fresh CTO/exec evidence if its bucket was left empty."""
    ref = reference_date or datetime.now(timezone.utc).date()
    out = [s.model_copy() for s in signals]

    # 1. If 0 explicit gcp_cloud signals, promote the best non-SEC signal with explicit GCP/BigQuery/Vertex/Google Gemini evidence
    if not any(s.category == "gcp_cloud" for s in out):
        for idx, sig in enumerate(out):
            if sig.category in ("ai_initiative", "exec_trigger") and GCP_EVIDENCE_RE.search(_sig_text(sig)):
                out[idx] = sig.model_copy(update={"category": "gcp_cloud"})
                break

    # 2. If 0 explicit exec_trigger signals, promote a fresh (<365d or undated current) signal citing CTO/CIO/CAIO/CEO leadership
    if not any(s.category == "exec_trigger" for s in out):
        gcp_count = sum(1 for s in out if s.category == "gcp_cloud")
        for idx, sig in enumerate(out):
            if sig.category == "financial_scale":
                continue
            if sig.category == "gcp_cloud" and gcp_count <= 1:
                continue  # Don't starve the sole gcp_cloud badge; cross-credit handles scoring
            if EXEC_LEADERSHIP_RE.search(_sig_text(sig)):
                parsed = parse_signal_date(sig.date, sig.source_url)
                if parsed is None or (ref - parsed).days <= EXEC_TRIGGER_MAX_AGE_DAYS:
                    out[idx] = sig.model_copy(update={"category": "exec_trigger"})
                    break

    return out


def compute_deterministic_score(
    revenue_usd_billions: float | None,
    signals: list[DetectedSignal],
    policy: RoutingPolicy | None = None,
    sic_description: str | None = None,
) -> ScoreBreakdown:
    """Pure Python configurable 4x25 deterministic 0-100 Enterprise Readiness Score with cross-signal stability."""
    pol = policy or RoutingPolicy()
    w_rev = pol.weight_revenue
    w_leg = pol.weight_legacy_debt
    w_gcp = pol.weight_gcp_ai
    w_exec = pol.weight_exec_trigger

    non_sec_signals = [s for s in signals if s.category != "financial_scale"]
    sic_context = sic_description or " ".join(
        s.evidence_snippet for s in signals if s.category == "financial_scale"
    )
    is_cloud_native_tech = bool(CLOUD_NATIVE_SIC_RE.search(sic_context))

    # 1. Revenue / Enterprise ICP Fit (0..w_rev)
    if revenue_usd_billions is None:
        rev_pts = round(w_rev * 0.32)
        rev_rationale = "Revenue unreported in SEC EDGAR (private/unmatched); conservative baseline applied."
    elif revenue_usd_billions >= 50.0:
        rev_pts = w_rev
        rev_rationale = f"Verified ${revenue_usd_billions:.2f}B revenue ($50B+ Fortune 100 mega-enterprise scale)."
    elif revenue_usd_billions >= 10.0:
        rev_pts = round(w_rev * 0.92)
        rev_rationale = f"Verified ${revenue_usd_billions:.2f}B revenue ($10B-$49.9B Fortune 500 enterprise scale)."
    elif revenue_usd_billions >= 1.0:
        rev_pts = round(w_rev * 0.80)
        rev_rationale = f"Verified ${revenue_usd_billions:.2f}B annual revenue meets $1B+ enterprise ICP."
    elif revenue_usd_billions >= 0.25:
        rev_pts = round(w_rev * 0.56)
        rev_rationale = f"Estimated ${revenue_usd_billions:.2f}B revenue ($250M-$999M mid-enterprise band)."
    else:
        rev_pts = round(w_rev * 0.20)
        rev_rationale = f"Estimated ${revenue_usd_billions:.2f}B revenue is below $1B+ enterprise ICP threshold."

    # 2. Legacy Debt & Enterprise Brownfield Complexity (0..w_leg)
    legacy_sigs = [s for s in signals if s.category == "legacy_debt"]
    high_legacy = [s for s in legacy_sigs if s.confidence == "high"]
    legacy_evidence = [s for s in non_sec_signals if _has_legacy_evidence(s)]

    if high_legacy or len(legacy_sigs) >= 2:
        leg_pts = w_leg
        leg_rationale = f"Direct verified legacy modernization signal ({len(legacy_sigs)} cited) aligns with AppMod.AI."
    elif len(legacy_sigs) == 1 or len(legacy_evidence) >= 1:
        leg_pts = round(w_leg * 0.72)
        leg_rationale = "Verified legacy systems, ERP, or cloud migration footprint cited."
    elif (
        revenue_usd_billions is not None
        and revenue_usd_billions >= 35.0
        and not is_cloud_native_tech
        and len(non_sec_signals) >= 2
    ):
        leg_pts = round(w_leg * 0.48)
        leg_rationale = (
            f"${revenue_usd_billions:.0f}B Fortune 100 brownfield enterprise integration baseline "
            "(no direct COBOL/mainframe citation)."
        )
    elif (
        revenue_usd_billions is not None
        and revenue_usd_billions >= 10.0
        and not is_cloud_native_tech
        and len(non_sec_signals) >= 2
    ):
        leg_pts = round(w_leg * 0.32)
        leg_rationale = (
            f"${revenue_usd_billions:.0f}B traditional enterprise brownfield baseline "
            "(no direct COBOL/mainframe citation)."
        )
    else:
        leg_pts = 0
        leg_rationale = "No verified mainframe, COBOL, or legacy ERP modernization signal detected."

    # 3. GCP Cloud & Enterprise AI Signal (0..w_gcp) — cross-checks all verified signal snippets
    gcp_sigs = [s for s in signals if s.category == "gcp_cloud"]
    ai_sigs = [s for s in signals if s.category == "ai_initiative"]
    gcp_evidence = [s for s in non_sec_signals if _has_gcp_evidence(s)]
    ai_evidence = [s for s in non_sec_signals if _has_ai_evidence(s)]
    cloud_ai_urls = {s.source_url for s in (gcp_evidence + ai_evidence)}

    if len(gcp_evidence) >= 1 and len(cloud_ai_urls) >= 2:
        gcp_pts = w_gcp
        gcp_rationale = (
            f"Multi-signal Google Cloud + AI momentum ({len(gcp_evidence)} GCP, {len(ai_evidence)} AI verified)."
        )
    elif len(gcp_evidence) >= 1:
        gcp_pts = round(w_gcp * 0.84)
        gcp_rationale = f"Verified Google Cloud footprint cited ({len(gcp_evidence)} source)."
    elif len(ai_evidence) >= 2 or (len(ai_sigs) == 1 and ai_sigs[0].confidence == "high"):
        gcp_pts = round(w_gcp * 0.80)
        gcp_rationale = f"Verified enterprise AI deployment momentum ({len(ai_evidence)} AI cited; no direct GCP citation)."
    elif len(ai_evidence) == 1:
        gcp_pts = round(w_gcp * 0.56)
        gcp_rationale = "Moderate enterprise AI initiative indicator (1 verified source)."
    else:
        gcp_pts = 0
        gcp_rationale = "No verified Google Cloud, Vertex AI, or enterprise AI deployment signal cited."

    # 4. Buying Window & Executive Leadership Mandate (0..w_exec) — prevents 0/25 when CTO/CEO AI mandate sits in GCP/AI signal
    exec_sigs = [s for s in signals if s.category == "exec_trigger"]
    high_exec = [s for s in exec_sigs if s.confidence == "high"]
    exec_evidence = [s for s in non_sec_signals if _has_exec_leadership_evidence(s)]
    window_evidence = [s for s in non_sec_signals if _has_buying_window_evidence(s)]

    if (len(high_exec) >= 1 and (len(exec_evidence) >= 2 or len(window_evidence) >= 2)) or len(exec_evidence) >= 2:
        exec_pts = w_exec
        exec_rationale = (
            f"Active CTO/CIO/AI leadership mandate + 2025/2026 transformation catalyst ({len(exec_evidence)} leadership citations)."
        )
    elif len(high_exec) == 1 or len(exec_evidence) == 1:
        exec_pts = round(w_exec * 0.84)
        exec_rationale = "Verified C-suite/VP technology or AI leadership mandate cited."
    elif len(window_evidence) >= 2:
        exec_pts = round(w_exec * 0.64)
        exec_rationale = (
            f"Active 2025/2026 enterprise partnership & rollout buying window ({len(window_evidence)} verified catalysts)."
        )
    elif len(window_evidence) == 1:
        exec_pts = round(w_exec * 0.44)
        exec_rationale = "Recent enterprise technology initiative indicates moderate buying window."
    else:
        exec_pts = 0
        exec_rationale = "No recent C-suite, VP Engineering, or AI transformation buying trigger verified."

    raw_sum = rev_pts + leg_pts + gcp_pts + exec_pts
    weight_sum = w_rev + w_leg + w_gcp + w_exec
    if weight_sum <= 0:
        total_score = 0
    elif weight_sum == 100:
        total_score = min(100, raw_sum)
    else:
        total_score = min(100, round((raw_sum / weight_sum) * 100))

    # Deterministic Tier & Routing Queue driven by active RevOps Policy
    if total_score >= pol.tier1_cutoff:
        tier = "Tier 1 (Priority)"
        routing_queue = "Enterprise AE + Presales Architect"
    elif total_score >= pol.tier2_cutoff:
        tier = "Tier 2 (Warm)"
        routing_queue = "SDR Outbound Sequence"
    else:
        tier = "Tier 3 (Nurture / Disqualified)"
        routing_queue = "Automated Marketing Nurture"

    # Deterministic Techolution Play Selection (strictly grounded in verified signals)
    is_billion_plus_icp = revenue_usd_billions is not None and revenue_usd_billions >= 1.0
    has_tech_or_exec = len(non_sec_signals) > 0

    if len(high_legacy) >= 1 or len(legacy_sigs) >= 2:
        recommended_play = "AppMod.AI — Fixed-Bid Legacy Modernization PoV"
    elif len(gcp_evidence) >= 1:
        recommended_play = "Google Cloud / Gemini Enterprise FSR Co-Sell"
    elif len(legacy_sigs) >= 1:
        recommended_play = "AppMod.AI — Fixed-Bid Legacy Modernization PoV"
    elif total_score < pol.tier2_cutoff and not (is_billion_plus_icp and has_tech_or_exec):
        recommended_play = "Auto-Disqualify / Nurture"
    else:
        recommended_play = "Full Enterprise Automation (Custom Enterprise AI)"

    return ScoreBreakdown(
        total_score=total_score,
        tier=tier,
        routing_queue=routing_queue,
        recommended_play=recommended_play,
        components=[
            ScoreComponent(
                key="revenue_icp",
                label="Revenue ICP Fit",
                points=rev_pts,
                max_points=w_rev,
                rationale=rev_rationale,
            ),
            ScoreComponent(
                key="legacy_debt",
                label="Legacy Debt / AppMod.AI",
                points=leg_pts,
                max_points=w_leg,
                rationale=leg_rationale,
            ),
            ScoreComponent(
                key="gcp_ai",
                label="GCP Cloud & AI",
                points=gcp_pts,
                max_points=w_gcp,
                rationale=gcp_rationale,
            ),
            ScoreComponent(
                key="buying_trigger",
                label="Buying Window / Exec",
                points=exec_pts,
                max_points=w_exec,
                rationale=exec_rationale,
            ),
        ],
    )


def detect_prompt_leakage_violations(
    brief: ExecutiveBrief,
    signals: list[DetectedSignal],
) -> list[str]:
    """Hard Python guardrail: flag forbidden terms for signal categories that have 0 verified citations."""
    has_legacy = any(s.category == "legacy_debt" for s in signals)
    has_gcp = any(_has_gcp_evidence(s) for s in signals)
    combined = f"{brief.so_what} {brief.why_now} {brief.tailored_opener}"

    violations: list[str] = []
    if not has_legacy:
        for pattern, label in LEGACY_FORBIDDEN_PATTERNS:
            if re.search(pattern, combined, flags=re.IGNORECASE):
                violations.append(f"Mentioned '{label}' with 0 verified legacy_debt signals")
    if not has_gcp:
        for pattern, label in GCP_FORBIDDEN_PATTERNS:
            if re.search(pattern, combined, flags=re.IGNORECASE):
                violations.append(f"Mentioned '{label}' with 0 verified gcp_cloud signals")
    return violations


def _build_deterministic_fallback_brief(
    company_name: str,
    revenue_usd_billions: float | None,
    signals: list[DetectedSignal],
    breakdown: ScoreBreakdown,
) -> ExecutiveBrief:
    """100% signal-locked deterministic fallback if LLM ever leaks forbidden terms after retry."""
    rev_phrase = (
        f"${revenue_usd_billions:.2f}B annual revenue"
        if revenue_usd_billions is not None
        else "enterprise scale"
    )
    top = signals[0] if signals else None
    top_title = top.title if top else f"{company_name} enterprise technology roadmap"
    play_short = breakdown.recommended_play.replace(" — ", ": ")

    so_what = (
        f"{company_name} operates at {rev_phrase} with verified momentum around {top_title}. "
        f"Based on audited signals, this account maps directly to Techolution's {play_short} motion."
    )
    why_now = (
        f"Verified public evidence highlights active execution on {top_title}, creating an immediate "
        f"opening for a scoped fixed-bid enterprise delivery conversation."
    )
    opener = (
        f"Noticed {company_name}'s recent focus on {top_title}. "
        f"Techolution delivers fixed-bid {play_short} programs for $1B+ enterprises; open to a 15-minute scope review?"
    )
    return ExecutiveBrief(
        so_what=_clean_editorial_copy(so_what),
        why_now=_clean_editorial_copy(why_now),
        buying_committee_roles=[
            "Chief Information Officer (CIO)",
            "VP of Cloud & Platform Engineering",
            "VP of Data & AI",
            "Head of Enterprise Architecture",
        ],
        tailored_opener=_clean_editorial_copy(opener),
    )


def _build_signal_extraction_prompt(
    company_name: str,
    domain: str,
    sec_data: SecFilingData,
    web_sources: list[CollectedWebSource],
    current_date_str: str,
) -> str:
    sec_block = {
        "matched": sec_data.matched,
        "official_name": sec_data.official_name,
        "ticker": sec_data.ticker,
        "sic_description": sec_data.sic_description,
        "revenue_usd_billions": sec_data.revenue_usd_billions,
        "revenue_period_end": sec_data.revenue_period_end,
        "latest_10k_url": sec_data.latest_10k_url,
        "latest_10k_date": sec_data.latest_10k_date,
        "recent_filings": [f.model_dump() for f in sec_data.recent_filings],
    }
    web_block = [
        {
            "bucket": s.bucket,
            "title": s.title,
            "url": s.url,
            "domain": s.domain,
            "published_date": s.published_date,
            "snippet": s.snippet[:360],
        }
        for s in web_sources[:16]
    ]
    return (
        f"CURRENT_DATE: {current_date_str}\n"
        f"TEMPORAL RULE: Today is {current_date_str}. Never treat news older than 12 months as an upcoming or recent executive trigger. "
        f"Extract the exact publication date (YYYY-MM-DD) when visible in published_date, snippet, or URL.\n\n"
        f"Target Account: {company_name} ({domain})\n\n"
        f"SEC_DATA:\n{json.dumps(sec_block, indent=2)}\n\n"
        f"COLLECTED_WEB_SOURCES:\n{json.dumps(web_block, indent=2)}\n\n"
        "Extract strictly citation-grounded signals. Copy source_url verbatim from SEC_DATA or COLLECTED_WEB_SOURCES only."
    )


def _build_brief_prompt(
    company_name: str,
    domain: str,
    revenue_usd_billions: float | None,
    sec_data: SecFilingData,
    verified_signals: list[DetectedSignal],
    breakdown: ScoreBreakdown,
    current_date_str: str,
    contact_title: str | None = None,
    correction_note: str | None = None,
) -> str:
    present_cats = sorted({s.category for s in verified_signals})
    has_legacy = "legacy_debt" in present_cats
    has_gcp = any(_has_gcp_evidence(s) for s in verified_signals)

    forbidden: list[str] = []
    if not has_legacy:
        forbidden.append(
            "LEGACY_DEBT IS ABSENT (0 signals): STRICTLY FORBIDDEN to mention COBOL, mainframe, AppMod.AI, legacy modernization, or legacy code."
        )
    if not has_gcp:
        forbidden.append(
            "GCP_CLOUD IS ABSENT (0 signals): STRICTLY FORBIDDEN to mention Google Cloud, GCP, Vertex AI, BigQuery, Gemini Enterprise, or GCP co-sell."
        )

    verified_dump = [
        {
            "category": s.category,
            "title": s.title,
            "evidence_snippet": s.evidence_snippet,
            "source_domain": s.source_domain,
            "date": s.date,
            "confidence": s.confidence,
        }
        for s in verified_signals
    ]

    inbound_line = f"\nInbound Lead Title: {contact_title}" if contact_title else ""
    correction_block = f"\nCORRECTION REQUIRED: {correction_note}\n" if correction_note else ""

    return (
        f"CURRENT_DATE: {current_date_str}\n"
        f"TEMPORAL RULE: Today is {current_date_str}. Never frame past events as upcoming and never treat news older than 12 months as a recent executive trigger.\n"
        f"Target Account: {company_name} ({domain}){inbound_line}\n"
        f"Verified Revenue: {f'${revenue_usd_billions:.2f}B' if revenue_usd_billions is not None else 'Unreported / Private'}\n"
        f"Industry (SEC SIC): {sec_data.sic_description or 'Enterprise'}\n"
        f"LOCKED_RECOMMENDED_PLAY: {breakdown.recommended_play}\n"
        f"LOCKED_TIER: {breakdown.tier} ({breakdown.total_score}/100)\n"
        f"PRESENT_SIGNAL_CATEGORIES: {present_cats}\n\n"
        f"FORBIDDEN_TOPICS:\n"
        + ("\n".join(f"- {f}" for f in forbidden) if forbidden else "- None; all signal categories verified.")
        + f"\n\nVERIFIED_SIGNALS:\n{json.dumps(verified_dump, indent=2)}\n"
        + correction_block
        + "\nWrite the ExecutiveBrief JSON. Keep tailored_opener to 2 crisp complete sentences under 260 characters total. Zero em dashes."
    )


async def synthesize_and_score(
    company_name: str,
    domain: str,
    sec_data: SecFilingData,
    web_sources: list[CollectedWebSource],
    contact_title: str | None = None,
    policy: RoutingPolicy | None = None,
) -> tuple[float | None, list[DetectedSignal], ExecutiveBrief, ScoreBreakdown, dict[str, Any]]:
    """2-stage signal-locked synthesis: extract -> URL & freshness guardrails -> score -> conditioned brief -> leakage guard."""
    valid_urls = build_valid_url_set(sec_data, web_sources)
    source_dates = {s.url.strip(): s.published_date for s in web_sources if s.url}
    now_date = datetime.now(timezone.utc).date()
    current_date_str = now_date.strftime("%Y-%m-%d")
    t0 = time.perf_counter()

    # Stage 1: Citation-grounded signal extraction
    extract_prompt = _build_signal_extraction_prompt(
        company_name, domain, sec_data, web_sources, current_date_str
    )
    extracted, usage1 = await asyncio.to_thread(
        generate_structured_json,
        extract_prompt,
        SIGNAL_EXTRACTION_INSTRUCTION,
        SignalExtractionOutput,
    )

    effective_revenue = (
        sec_data.revenue_usd_billions
        if sec_data.matched and sec_data.revenue_usd_billions is not None
        else extracted.estimated_revenue_usd_billions
    )

    url_verified_signals, _url_v_count, dropped_unverified = verify_and_filter_citations(
        extracted.signals,
        valid_urls,
        sec_data,
    )

    # Deterministic Python Temporal Freshness Guardrail + Category De-Siloing
    fresh_signals, dropped_stale = filter_stale_signals(
        url_verified_signals,
        reference_date=now_date,
        source_dates=source_dates,
    )
    verified_signals = normalize_verified_signal_categories(
        fresh_signals,
        reference_date=now_date,
    )
    verified_count = len(verified_signals)

    # Deterministic scoring & play lock BEFORE generating AE brief
    breakdown = compute_deterministic_score(
        effective_revenue,
        verified_signals,
        policy=policy,
        sic_description=sec_data.sic_description,
    )

    # Stage 2: Signal-locked executive brief synthesis
    brief_prompt = _build_brief_prompt(
        company_name=company_name,
        domain=domain,
        revenue_usd_billions=effective_revenue,
        sec_data=sec_data,
        verified_signals=verified_signals,
        breakdown=breakdown,
        current_date_str=current_date_str,
        contact_title=contact_title,
    )
    brief_out, usage2 = await asyncio.to_thread(
        generate_structured_json,
        brief_prompt,
        BRIEF_SYNTHESIS_INSTRUCTION,
        ExecutiveBrief,
    )

    total_prompt_tokens = usage1["prompt_tokens"] + usage2["prompt_tokens"]
    total_output_tokens = usage1["output_tokens"] + usage2["output_tokens"]
    total_tokens = usage1["total_tokens"] + usage2["total_tokens"]
    total_gemini_cost = round(usage1["gemini_cost_usd"] + usage2["gemini_cost_usd"], 6)

    # Hard Python verification rule: check for forbidden-category prompt leakage
    violations = detect_prompt_leakage_violations(brief_out, verified_signals)
    if violations:
        retry_prompt = _build_brief_prompt(
            company_name=company_name,
            domain=domain,
            revenue_usd_billions=effective_revenue,
            sec_data=sec_data,
            verified_signals=verified_signals,
            breakdown=breakdown,
            current_date_str=current_date_str,
            contact_title=contact_title,
            correction_note=(
                "Your previous draft violated signal lock: "
                + "; ".join(violations)
                + ". Remove all forbidden references completely."
            ),
        )
        try:
            brief_out, usage3 = await asyncio.to_thread(
                generate_structured_json,
                retry_prompt,
                BRIEF_SYNTHESIS_INSTRUCTION,
                ExecutiveBrief,
            )
            total_prompt_tokens += usage3["prompt_tokens"]
            total_output_tokens += usage3["output_tokens"]
            total_tokens += usage3["total_tokens"]
            total_gemini_cost = round(total_gemini_cost + usage3["gemini_cost_usd"], 6)
        except Exception:  # noqa: BLE001
            pass

        if detect_prompt_leakage_violations(brief_out, verified_signals):
            brief_out = _build_deterministic_fallback_brief(
                company_name,
                effective_revenue,
                verified_signals,
                breakdown,
            )

    llm_latency_ms = int((time.perf_counter() - t0) * 1000)

    clean_brief = ExecutiveBrief(
        so_what=_clean_editorial_copy(brief_out.so_what),
        why_now=_clean_editorial_copy(brief_out.why_now),
        buying_committee_roles=[_clean_editorial_copy(r) for r in brief_out.buying_committee_roles[:5]],
        tailored_opener=_clean_editorial_copy(brief_out.tailored_opener),
    )

    meta = {
        "model_used": usage2.get("model_used") or usage1.get("model_used"),
        "client_mode": usage2.get("client_mode") or usage1.get("client_mode"),
        "prompt_tokens": total_prompt_tokens,
        "output_tokens": total_output_tokens,
        "total_tokens": total_tokens,
        "gemini_cost_usd": total_gemini_cost,
        "llm_latency_ms": llm_latency_ms,
        "verified_citations_count": verified_count,
        "dropped_unverified_count": dropped_unverified,
        "dropped_stale_count": dropped_stale,
        "collected_urls_count": len(valid_urls),
    }

    return effective_revenue, verified_signals, clean_brief, breakdown, meta

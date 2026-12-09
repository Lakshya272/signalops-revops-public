from __future__ import annotations

import re
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402
from models import (  # noqa: E402
    AnalyzeAccountRequest,
    DetectedSignal,
    ExecutiveBrief,
    InboundWebhookPayload,
    RoutingPolicy,
    SecFilingData,
)
from services.collectors import (  # noqa: E402
    ResolvedEntity,
    _extract_latest_annual_revenue,
    check_inbound_fast_gate,
    is_source_about_company,
)
from services.pipeline import analyze_account, handle_inbound_webhook, resync_run_hubspot  # noqa: E402
from services.policy import preview_policy  # noqa: E402
from services.scorer import (  # noqa: E402
    compute_deterministic_score,
    detect_prompt_leakage_violations,
    filter_stale_signals,
    normalize_verified_signal_categories,
    verify_and_filter_citations,
)
from services.slack import safe_truncate_sentence  # noqa: E402


def _sig(category: str, url: str = "https://example.com/a", confidence: str = "high") -> DetectedSignal:
    return DetectedSignal(
        category=category,  # type: ignore[arg-type]
        title=f"Verified {category}",
        evidence_snippet="Concrete evidence snippet.",
        source_url=url,
        source_domain="example.com",
        date="2026-01-15",
        confidence=confidence,  # type: ignore[arg-type]
    )


def test_deterministic_scoring_4x25_tier1_multi_signal():
    signals = [
        _sig("legacy_debt", "https://example.com/1", "high"),
        _sig("gcp_cloud", "https://example.com/2", "high"),
        _sig("ai_initiative", "https://example.com/3", "high"),
        _sig("exec_trigger", "https://example.com/4", "high"),
        _sig("exec_trigger", "https://example.com/5", "medium"),
    ]
    res = compute_deterministic_score(83.17, signals, policy=RoutingPolicy())
    assert res.total_score == 100
    assert res.tier == "Tier 1 (Priority)"
    assert res.routing_queue == "Enterprise AE + Presales Architect"
    assert "AppMod.AI" in res.recommended_play
    assert sum(c.points for c in res.components) == 100


def test_deterministic_scoring_4x25_fortune100_gcp_cosell_and_mid_fortune500_tier2():
    # $147B Fortune 100 enterprise with GCP + AI + Exec trigger (0 direct COBOL citations):
    # 25 (rev >= $50B) + 12 (Fortune 100 brownfield baseline) + 25 (gcp+ai) + 21 (1 high exec) = 83 -> Tier 1!
    signals = [
        _sig("gcp_cloud", "https://example.com/gcp1", "high"),
        _sig("ai_initiative", "https://example.com/ai1", "high"),
        _sig("exec_trigger", "https://example.com/exec1", "high"),
    ]
    res_f100 = compute_deterministic_score(147.64, signals, policy=RoutingPolicy())
    assert res_f100.total_score == 83
    assert res_f100.tier == "Tier 1 (Priority)"
    assert "Google Cloud" in res_f100.recommended_play

    # $22B enterprise ($10B-$49.9B band) with GCP + Exec (2 signals):
    # 23 (rev) + 8 ($10B+ brownfield baseline) + 21 (1 GCP) + 21 (1 high exec) = 73 -> Tier 2 (Warm)!
    mid_signals = [
        _sig("gcp_cloud", "https://example.com/gcp1", "high"),
        _sig("exec_trigger", "https://example.com/exec1", "high"),
    ]
    res = compute_deterministic_score(22.62, mid_signals, policy=RoutingPolicy())
    assert res.total_score == 73
    assert res.tier == "Tier 2 (Warm)"
    assert res.routing_queue == "SDR Outbound Sequence"
    assert "Google Cloud" in res.recommended_play

    # Under a relaxed RevOps policy (tier1_cutoff=70), it shifts cleanly to Tier 1!
    relaxed = RoutingPolicy(tier1_cutoff=70, tier2_cutoff=50)
    res_relaxed = compute_deterministic_score(22.62, mid_signals, policy=relaxed)
    assert res_relaxed.tier == "Tier 1 (Priority)"


def test_cross_signal_desiloing_prevents_zero_cto_or_gcp():
    # Even if LLM tags both articles as ai_initiative, explicit Google Cloud & CTO evidence are scored!
    siloed = [
        DetectedSignal(
            category="ai_initiative",
            title="Walmart Partners with Google Cloud to Launch Gemini Agentic Shopping in 2026",
            evidence_snippet="Walmart and Google Cloud expanded their retail AI partnership.",
            source_url="https://news.example.com/walmart-google-2026",
            source_domain="news.example.com",
            date="2026-01-12",
            confidence="high",
        ),
        DetectedSignal(
            category="ai_initiative",
            title="Inside Walmart's AI Strategy with Global CTO Suresh Kumar",
            evidence_snippet="Chief Technology Officer Suresh Kumar leads four enterprise AI super agents.",
            source_url="https://news.example.com/walmart-cto-ai",
            source_domain="news.example.com",
            date="2026-02-10",
            confidence="high",
        ),
    ]
    normalized = normalize_verified_signal_categories(siloed, reference_date=date(2026, 12, 9))
    cats = {s.category for s in normalized}
    assert "gcp_cloud" in cats
    assert "exec_trigger" in cats

    sb = compute_deterministic_score(713.16, normalized, policy=RoutingPolicy(), sic_description="Retail-Variety Stores")
    gcp_comp = next(c for c in sb.components if c.key == "gcp_ai")
    exec_comp = next(c for c in sb.components if c.key == "buying_trigger")
    assert gcp_comp.points == 25
    assert exec_comp.points >= 21
    assert sb.total_score >= 83
    assert sb.tier == "Tier 1 (Priority)"


def test_sec_xbrl_selects_latest_fiscal_year_not_discontinued_tag():
    fake_facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "form": "10-K",
                                "fp": "FY",
                                "start": "2009-02-01",
                                "end": "2010-01-31",
                                "val": 66_176_000_000,
                            }
                        ]
                    }
                },
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            # 90-day Q4 footnote inside 10-K must be ignored in favor of 365-day FY row
                            {
                                "form": "10-K",
                                "fp": "FY",
                                "start": "2025-11-01",
                                "end": "2026-01-31",
                                "val": 39_700_000_000,
                            },
                            {
                                "form": "10-K",
                                "fp": "FY",
                                "start": "2025-02-01",
                                "end": "2026-01-31",
                                "val": 159_514_000_000,
                            },
                        ]
                    }
                },
            }
        }
    }
    rev_b, rev_exact, end_date, tag = _extract_latest_annual_revenue(fake_facts)
    assert rev_b == 159.51
    assert rev_exact == 159_514_000_000
    assert end_date == "2026-01-31"
    assert tag == "RevenueFromContractWithCustomerExcludingAssessedTax"


def test_deterministic_scoring_small_company_tier3():
    res = compute_deterministic_score(0.05, [], policy=RoutingPolicy())
    assert res.total_score == 5
    assert res.tier == "Tier 3 (Nurture / Disqualified)"
    assert res.routing_queue == "Automated Marketing Nurture"
    assert res.recommended_play == "Auto-Disqualify / Nurture"


def test_deterministic_scoring_unknown_revenue_baseline():
    res = compute_deterministic_score(
        None,
        [_sig("ai_initiative", "https://example.com/ai", "high")],
        policy=RoutingPolicy(),
    )
    # Unknown = 8, legacy = 0, gcp/ai = 20, exec = 0 -> 28
    assert res.total_score == 28
    assert res.components[0].points == 8


def test_citation_guardrail_drops_hallucinated_urls():
    valid = {"https://sec.gov/10k", "https://news.example.com/gcp"}
    raw = [
        _sig("gcp_cloud", "https://news.example.com/gcp", "high"),
        _sig("legacy_debt", "https://hallucinated.fake/url", "high"),
    ]
    sec = SecFilingData(matched=False)
    verified, v_count, d_count = verify_and_filter_citations(raw, valid, sec)
    assert v_count == 1
    assert d_count == 1
    assert verified[0].source_url == "https://news.example.com/gcp"


def test_temporal_freshness_guardrail_drops_stale_2024_exec_trigger():
    ref = date(2026, 12, 9)
    stale_macys_cio = DetectedSignal(
        category="exec_trigger",
        title="Macy's Names Keith Credendino as CIO",
        evidence_snippet="Macy's will install Keith Credendino as CIO in August.",
        source_url="https://news.example.com/2024/07/15/macys-cio",
        source_domain="news.example.com",
        date="2024-07-15",
        confidence="high",
    )
    stale_ai_url_embedded = DetectedSignal(
        category="ai_initiative",
        title="Old 2024 AI Pilot",
        evidence_snippet="Older AI pilot article.",
        source_url="https://news.example.com/2024/05/01/old-ai",
        source_domain="news.example.com",
        date=None,  # URL date /2024/05/01/ (>730d) is caught deterministically
        confidence="high",
    )
    active_multiyear_gcp = DetectedSignal(
        category="gcp_cloud",
        title="The Home Depot Extends Multi-Year Relationship with Google Cloud",
        evidence_snippet="Multi-year Google Cloud infrastructure partnership.",
        source_url="https://www.googlecloudpresscorner.com/2024-04-11-Home-Depot-Google-Cloud",
        source_domain="googlecloudpresscorner.com",
        date="2024-04-11",
        confidence="high",
    )
    fresh_exec = DetectedSignal(
        category="exec_trigger",
        title="2026 CTO Appointment",
        evidence_snippet="Named CTO in March 2026.",
        source_url="https://news.example.com/2026/03/31/new-cto",
        source_domain="news.example.com",
        date="2026-03-31",
        confidence="high",
    )
    sec_10k = DetectedSignal(
        category="financial_scale",
        title="SEC 10-K FY2025",
        evidence_snippet="Annual filing.",
        source_url="https://www.sec.gov/Archives/edgar/data/1/10k.htm",
        source_domain="sec.gov",
        date="2026-03-27",
        confidence="high",
    )

    kept, dropped_stale = filter_stale_signals(
        [stale_macys_cio, stale_ai_url_embedded, active_multiyear_gcp, fresh_exec, sec_10k],
        reference_date=ref,
    )
    assert dropped_stale == 2
    assert len(kept) == 3
    assert [s.title for s in kept] == [
        "The Home Depot Extends Multi-Year Relationship with Google Cloud",
        "2026 CTO Appointment",
        "SEC 10-K FY2025",
    ]

    # Confirm dropped stale exec trigger awards 0 Buying Window points!
    kept_stale_only, dropped_only = filter_stale_signals([stale_macys_cio], reference_date=ref)
    assert dropped_only == 1
    assert kept_stale_only == []
    score = compute_deterministic_score(22.62, kept_stale_only, policy=RoutingPolicy())
    buying_comp = next(c for c in score.components if c.key == "buying_trigger")
    assert buying_comp.points == 0


def test_generalized_entity_disambiguation_and_spam_filter():
    target_ent = ResolvedEntity(
        raw_name="target",
        brand_name="Target",
        official_name="Target Corporation",
        query_anchor="Target Corporation",
        domain="target.com",
        sec_entry=None,
    )
    # Rejects TechTarget domain, generic English collocations ("Target Users"), and verb usage
    assert not is_source_about_company(
        "Google Cloud to inject Gemini into data tools | TechTarget",
        "Cloud analytics overview.",
        "https://www.techtarget.com/news/google-cloud",
        target_ent,
    )
    assert not is_source_about_company(
        "Legacy Modernization - Target Users of 900+ Technologies",
        "Marketing list of target users.",
        "https://datainfometrix.com/list",
        target_ent,
    )
    # Accepts real Target Corp articles and corporate.target.com subdomains
    assert is_source_about_company(
        "Target taps Google Cloud as vendor refuses to be distant third",
        "Retailer Target uses Google Cloud for e-commerce and stores.",
        "https://www.retaildive.com/news/target-taps-google-cloud",
        target_ent,
    )
    assert is_source_about_company(
        "Target Shopping Experiences in Conversational AI",
        "Google Gemini integration.",
        "https://corporate.target.com/press/2026/01/google-gemini",
        target_ent,
    )

    walmart_ent = ResolvedEntity(
        raw_name="Walmart",
        brand_name="Walmart",
        official_name="Walmart Inc.",
        query_anchor="Walmart",
        domain="walmart.com",
        sec_entry=None,
    )
    # Rejects ex-employee hires at other companies ("PayPal hires Walmart exec...")
    assert not is_source_about_company(
        "PayPal hires Walmart exec as chief technology officer in AI push",
        "PayPal named a former Walmart executive as its new CTO.",
        "https://datafloq.com/wire/paypal-hires-walmart-exec-as-chief-tech",
        walmart_ent,
    )
    assert not is_source_about_company(
        "Yum! Shifts AI Into High Gear With New Chief AI Officer",
        "Yum Brands tapped a former Walmart technology leader.",
        "https://hospitalitytech.com/yum-shifts-ai-high-gear",
        walmart_ent,
    )


def test_signal_locked_brief_guardrail_catches_cobol_and_gcp_leakage():
    gcp_only_signals = [_sig("gcp_cloud", "https://example.com/gcp", "high")]
    leaky_brief = ExecutiveBrief(
        so_what="Kroger is scaling Google Cloud while retiring legacy COBOL and mainframe dependencies.",
        why_now="Recent 2026 announcement.",
        buying_committee_roles=["CIO"],
        tailored_opener="We can help with AppMod.AI to migrate your COBOL systems.",
    )
    violations = detect_prompt_leakage_violations(leaky_brief, gcp_only_signals)
    assert len(violations) >= 3
    assert any("COBOL" in v for v in violations)
    assert any("mainframe" in v for v in violations)
    assert any("AppMod.AI" in v for v in violations)

    legacy_only_signals = [_sig("legacy_debt", "https://example.com/leg", "high")]
    leaky_gcp_brief = ExecutiveBrief(
        so_what="Bank is modernizing mainframe workloads.",
        why_now="Active hiring.",
        buying_committee_roles=["CIO"],
        tailored_opener="Let's co-sell Google Cloud and Vertex AI together.",
    )
    gcp_violations = detect_prompt_leakage_violations(leaky_gcp_brief, legacy_only_signals)
    assert any("Google Cloud" in v for v in gcp_violations)


def test_slack_safe_truncate_never_cuts_mid_word():
    long_text = (
        "Noticed Kroger's 2026 expansion with Google Cloud across store analytics and merchandising workflows. "
        "Techolution is a Google Cloud Premier Partner helping Fortune 500 grocers ship production Gemini Enterprise tools on fixed-bid scopes. "
        "Would you have fifteen minutes next week to compare notes on accelerating your Vertex AI roadmap cleanly?"
    )
    truncated = safe_truncate_sentence(long_text, max_chars=230)
    assert len(truncated) <= 233
    assert truncated.endswith(".")  # Cut cleanly at complete sentence boundary!
    assert not truncated.endswith("cle")

    # Even without a sentence period, never cut mid-word
    one_sentence = "word " * 80
    word_cut = safe_truncate_sentence(one_sentence.strip(), max_chars=120)
    assert word_cut.endswith("...")
    assert word_cut[:-3].endswith("word")


def test_fast_gate_rules():
    assert check_inbound_fast_gate("alex.student@gmail.com", "Student")[0] is True
    assert check_inbound_fast_gate("jane@stanford.edu", "Researcher")[0] is True
    assert check_inbound_fast_gate("sam@kroger.com", "Software Engineering Intern")[0] is True
    assert check_inbound_fast_gate("sarah.chen@kroger.com", "VP of Cloud Engineering")[0] is False


@pytest.mark.asyncio
async def test_inbound_webhook_fast_disqualification_live():
    t0 = time.perf_counter()
    res = await handle_inbound_webhook(
        InboundWebhookPayload(
            name="Alex Rivera",
            email="alex.student@gmail.com",
            title="Computer Science Student",
            company="Personal",
            domain="gmail.com",
            source="inbound_webhook",
        )
    )
    elapsed = time.perf_counter() - t0
    assert res.is_disqualified is True
    assert res.telemetry.fast_gated is True
    assert res.trigger_source == "inbound_webhook"
    assert res.telemetry.estimated_cost_usd == 0.0
    assert "Tier 3" in res.score_breakdown.tier
    assert res.hubspot_sync.mode in ("live", "dry_run")
    assert res.slack_alert.sent is False
    assert elapsed < 5.0


@pytest.mark.asyncio
@pytest.mark.skipif(
    not (settings.gemini_api_key and settings.tavily_api_key),
    reason="Requires GEMINI_API_KEY and TAVILY_API_KEY in backend/.env for live E2E test",
)
async def test_live_e2e_kroger_signal_locked_zero_cobol_and_idempotency():
    res1 = await analyze_account(
        AnalyzeAccountRequest(
            company_name="Kroger",
            domain="kroger.com",
            force_refresh=True,
            notify_slack=False,  # Keep #revops-account-alerts spotless during automated pytest
            sync_hubspot=True,
            source_mode="target_account",
        )
    )
    assert res1.sec_data.matched is True
    assert res1.sec_data.ticker == "KR"
    assert res1.estimated_revenue_usd_billions is not None and res1.estimated_revenue_usd_billions > 100
    assert len(res1.signals) >= 2
    assert res1.telemetry.verified_citations_count == len(res1.signals)
    assert "—" not in res1.executive_brief.tailored_opener

    # Verify ZERO prompt leakage on Kroger
    has_legacy = any(s.category == "legacy_debt" for s in res1.signals)
    if not has_legacy:
        combined = f"{res1.executive_brief.so_what} {res1.executive_brief.why_now} {res1.executive_brief.tailored_opener}"
        assert not re.search(r"\bcobol\b", combined, re.I), f"COBOL leaked: {combined}"
        assert not re.search(r"\bmainframe\b", combined, re.I), f"mainframe leaked: {combined}"
        assert not re.search(r"appmod\.ai", combined, re.I), f"AppMod.AI leaked: {combined}"

    if settings.hubspot_enabled:
        assert res1.hubspot_sync.mode == "live"
        assert res1.hubspot_sync.hubspot_company_id is not None
        if settings.hubspot_portal_id:
            assert f"/contacts/{settings.hubspot_portal_id}/record/0-2/" in (res1.hubspot_sync.hubspot_company_url or "")

        # Verify idempotent HubSpot re-sync (same ID, zero duplicates)
        res2 = await resync_run_hubspot(res1.id)
        assert res2 is not None
        assert res2.hubspot_sync.company_action == "updated"
        assert res2.hubspot_sync.hubspot_company_id == res1.hubspot_sync.hubspot_company_id
    else:
        assert res1.hubspot_sync.mode == "dry_run"

    # Verify $0 policy dry-run preview executes in pure Python (<100ms)
    preview = await preview_policy(RoutingPolicy(tier1_cutoff=65, tier2_cutoff=45))
    assert preview.elapsed_ms < 250
    assert preview.projected_counts.tier1 >= 1

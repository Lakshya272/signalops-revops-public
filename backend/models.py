from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


SignalCategory = Literal[
    "legacy_debt",
    "gcp_cloud",
    "exec_trigger",
    "ai_initiative",
    "financial_scale",
]
SignalConfidence = Literal["high", "medium"]
SourceMode = Literal[
    "target_account",
    "inbound_lead",
    "batch_csv",
    "seed_demo",
    "hubspot_auto_watcher",
    "inbound_webhook",
]


class RoutingPolicy(BaseModel):
    tier1_cutoff: int = Field(default=82, ge=60, le=95)
    tier2_cutoff: int = Field(default=55, ge=30, le=75)
    weight_revenue: int = Field(default=25, ge=0, le=50)
    weight_legacy_debt: int = Field(default=25, ge=0, le=50)
    weight_gcp_ai: int = Field(default=25, ge=0, le=50)
    weight_exec_trigger: int = Field(default=25, ge=0, le=50)
    updated_at: str | None = None


class PolicyTierCounts(BaseModel):
    tier1: int
    tier2: int
    tier3: int


class PolicyAccountDiff(BaseModel):
    run_id: str
    company_name: str
    domain: str
    old_score: int
    new_score: int
    old_tier: str
    new_tier: str
    old_queue: str
    new_queue: str
    old_play: str
    new_play: str
    tier_changed: bool
    score_changed: bool


class PolicyPreviewResponse(BaseModel):
    current_policy: RoutingPolicy
    candidate_policy: RoutingPolicy
    current_counts: PolicyTierCounts
    projected_counts: PolicyTierCounts
    slack_alert_delta_pct: float
    slack_alert_delta_label: str
    changed_accounts: list[PolicyAccountDiff]
    all_affected_count: int
    elapsed_ms: int


class PolicyApplyResponse(BaseModel):
    policy: RoutingPolicy
    preview: PolicyPreviewResponse
    hubspot_updated_count: int
    hubspot_errors: list[str] = Field(default_factory=list)


class AnalyzeAccountRequest(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=200)
    domain: str | None = Field(default=None, max_length=200)
    contact_name: str | None = Field(default=None, max_length=160)
    contact_email: str | None = Field(default=None, max_length=200)
    contact_title: str | None = Field(default=None, max_length=160)
    force_refresh: bool = False
    notify_slack: bool = True
    sync_hubspot: bool = True
    source_mode: SourceMode = "target_account"
    trigger_source: str = "manual_ui"
    target_hubspot_company_id: str | None = None


class InboundWebhookPayload(BaseModel):
    name: str | None = None
    email: str | None = None
    title: str | None = None
    company: str | None = None
    domain: str | None = None
    source: str | None = "inbound_webhook"


class BatchAccountItem(BaseModel):
    company_name: str = Field(..., min_length=1, max_length=200)
    domain: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_title: str | None = None


class BatchAnalyzeRequest(BaseModel):
    accounts: list[BatchAccountItem] = Field(..., min_length=1, max_length=10)
    force_refresh: bool = False
    notify_slack: bool = False
    sync_hubspot: bool = True


class DetectedSignal(BaseModel):
    category: SignalCategory
    title: str
    evidence_snippet: str
    source_url: str
    source_domain: str = ""
    date: str | None = None
    confidence: SignalConfidence


class SignalExtractionOutput(BaseModel):
    estimated_revenue_usd_billions: float | None = None
    signals: list[DetectedSignal] = Field(default_factory=list)


class ExecutiveBrief(BaseModel):
    so_what: str
    why_now: str
    buying_committee_roles: list[str]
    tailored_opener: str


class LLMExtractionOutput(BaseModel):
    estimated_revenue_usd_billions: float | None = None
    signals: list[DetectedSignal] = Field(default_factory=list)
    executive_brief: ExecutiveBrief


class ScoreComponent(BaseModel):
    key: str
    label: str
    points: int
    max_points: int
    rationale: str


class ScoreBreakdown(BaseModel):
    total_score: int
    tier: str
    routing_queue: str
    recommended_play: str
    components: list[ScoreComponent]


class SecFilingLink(BaseModel):
    form: str
    filing_date: str
    url: str
    description: str


class SecFilingData(BaseModel):
    matched: bool = False
    cik: str | None = None
    official_name: str | None = None
    ticker: str | None = None
    sic_description: str | None = None
    revenue_usd_billions: float | None = None
    revenue_usd_exact: int | None = None
    revenue_period_end: str | None = None
    revenue_tag: str | None = None
    latest_10k_url: str | None = None
    latest_10k_date: str | None = None
    recent_filings: list[SecFilingLink] = Field(default_factory=list)
    note: str | None = None


class CollectedWebSource(BaseModel):
    bucket: str
    title: str
    url: str
    domain: str
    snippet: str
    published_date: str | None = None


class HubSpotSyncResult(BaseModel):
    mode: Literal["live", "dry_run", "skipped", "error"]
    company_action: str | None = None
    hubspot_company_id: str | None = None
    hubspot_company_url: str | None = None
    contact_action: str | None = None
    hubspot_contact_id: str | None = None
    hubspot_contact_url: str | None = None
    associated: bool = False
    properties_written: dict[str, Any] = Field(default_factory=dict)
    contact_properties_written: dict[str, Any] = Field(default_factory=dict)
    synced_at: str | None = None
    error: str | None = None


class SlackAlertResult(BaseModel):
    mode: Literal["live", "dry_run", "skipped", "error"]
    sent: bool = False
    reason: str
    http_status: int | None = None
    payload: dict[str, Any] | None = None
    sent_at: str | None = None


class RunTelemetry(BaseModel):
    latency_ms: int
    collector_latency_ms: int = 0
    llm_latency_ms: int = 0
    verified_citations_count: int = 0
    dropped_unverified_count: int = 0
    dropped_stale_count: int = 0
    collected_urls_count: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    gemini_cost_usd: float = 0.0
    tavily_cost_usd: float = 0.0
    estimated_cost_usd: float = 0.0
    model_used: str | None = None
    fast_gated: bool = False
    cached: bool = False


class AccountRunResult(BaseModel):
    id: str
    created_at: str
    source_mode: SourceMode
    trigger_source: str = "manual_ui"
    company_name: str
    domain: str
    contact_name: str | None = None
    contact_email: str | None = None
    contact_title: str | None = None
    is_disqualified: bool = False
    disqualification_reason: str | None = None
    sec_data: SecFilingData
    estimated_revenue_usd_billions: float | None = None
    signals: list[DetectedSignal] = Field(default_factory=list)
    executive_brief: ExecutiveBrief
    score_breakdown: ScoreBreakdown
    hubspot_sync: HubSpotSyncResult
    slack_alert: SlackAlertResult
    telemetry: RunTelemetry
    collected_sources: list[CollectedWebSource] = Field(default_factory=list)


class AggregateMetrics(BaseModel):
    total_runs: int
    tier1_count: int
    tier2_count: int
    tier3_count: int
    avg_latency_ms: int
    avg_cost_usd: float
    total_cost_usd: float
    est_analyst_hours_saved: float
    total_verified_citations: int
    total_dropped_citations: int


class RunsListResponse(BaseModel):
    runs: list[AccountRunResult]
    metrics: AggregateMetrics


class AutomationEvent(BaseModel):
    id: int | None = None
    timestamp: str
    event_type: str
    message: str
    company_name: str | None = None
    hubspot_company_id: str | None = None
    run_id: str | None = None


class AutomationStatusResponse(BaseModel):
    enabled: bool
    poll_interval_seconds: int
    last_poll_at: str | None = None
    auto_processed_count: int = 0
    is_polling: bool = False
    recent_events: list[AutomationEvent] = Field(default_factory=list)


class WatcherConfigRequest(BaseModel):
    enabled: bool
    poll_interval_seconds: int | None = Field(default=None, ge=5, le=300)

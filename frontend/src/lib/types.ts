export type SignalCategory =
  | "legacy_debt"
  | "gcp_cloud"
  | "exec_trigger"
  | "ai_initiative"
  | "financial_scale";

export interface RoutingPolicy {
  tier1_cutoff: number;
  tier2_cutoff: number;
  weight_revenue: number;
  weight_legacy_debt: number;
  weight_gcp_ai: number;
  weight_exec_trigger: number;
  updated_at?: string | null;
}

export interface PolicyTierCounts {
  tier1: number;
  tier2: number;
  tier3: number;
}

export interface PolicyAccountDiff {
  run_id: string;
  company_name: string;
  domain: string;
  old_score: number;
  new_score: number;
  old_tier: string;
  new_tier: string;
  old_queue: string;
  new_queue: string;
  old_play: string;
  new_play: string;
  tier_changed: boolean;
  score_changed: boolean;
}

export interface PolicyPreviewResponse {
  current_policy: RoutingPolicy;
  candidate_policy: RoutingPolicy;
  current_counts: PolicyTierCounts;
  projected_counts: PolicyTierCounts;
  slack_alert_delta_pct: number;
  slack_alert_delta_label: string;
  changed_accounts: PolicyAccountDiff[];
  all_affected_count: number;
  elapsed_ms: number;
}

export interface PolicyApplyResponse {
  policy: RoutingPolicy;
  preview: PolicyPreviewResponse;
  hubspot_updated_count: number;
  hubspot_errors: string[];
}

export interface AutomationEvent {
  id?: number | null;
  timestamp: string;
  event_type: string;
  message: string;
  company_name?: string | null;
  hubspot_company_id?: string | null;
  run_id?: string | null;
}

export interface AutomationStatusResponse {
  enabled: boolean;
  poll_interval_seconds: number;
  last_poll_at: string | null;
  auto_processed_count: number;
  is_polling: boolean;
  recent_events: AutomationEvent[];
}

export interface DetectedSignal {
  category: SignalCategory;
  title: string;
  evidence_snippet: string;
  source_url: string;
  source_domain: string;
  date: string | null;
  confidence: "high" | "medium";
}

export interface ExecutiveBrief {
  so_what: string;
  why_now: string;
  buying_committee_roles: string[];
  tailored_opener: string;
}

export interface ScoreComponent {
  key: string;
  label: string;
  points: number;
  max_points: number;
  rationale: string;
}

export interface ScoreBreakdown {
  total_score: number;
  tier: string;
  routing_queue: string;
  recommended_play: string;
  components: ScoreComponent[];
}

export interface SecFilingLink {
  form: string;
  filing_date: string;
  url: string;
  description: string;
}

export interface SecFilingData {
  matched: boolean;
  cik: string | null;
  official_name: string | null;
  ticker: string | null;
  sic_description: string | null;
  revenue_usd_billions: number | null;
  revenue_usd_exact: number | null;
  revenue_period_end: string | null;
  revenue_tag: string | null;
  latest_10k_url: string | null;
  latest_10k_date: string | null;
  recent_filings: SecFilingLink[];
  note: string | null;
}

export interface CollectedWebSource {
  bucket: string;
  title: string;
  url: string;
  domain: string;
  snippet: string;
  published_date: string | null;
}

export interface HubSpotSyncResult {
  mode: "live" | "dry_run" | "skipped" | "error";
  company_action: string | null;
  hubspot_company_id: string | null;
  hubspot_company_url: string | null;
  contact_action: string | null;
  hubspot_contact_id: string | null;
  hubspot_contact_url: string | null;
  associated: boolean;
  properties_written: Record<string, unknown>;
  contact_properties_written: Record<string, unknown>;
  synced_at: string | null;
  error: string | null;
}

export interface SlackAlertResult {
  mode: "live" | "dry_run" | "skipped" | "error";
  sent: boolean;
  reason: string;
  http_status: number | null;
  payload: Record<string, unknown> | null;
  sent_at: string | null;
}

export interface RunTelemetry {
  latency_ms: number;
  collector_latency_ms: number;
  llm_latency_ms: number;
  verified_citations_count: number;
  dropped_unverified_count: number;
  dropped_stale_count?: number;
  collected_urls_count: number;
  prompt_tokens: number;
  output_tokens: number;
  total_tokens: number;
  gemini_cost_usd: number;
  tavily_cost_usd: number;
  estimated_cost_usd: number;
  model_used: string | null;
  fast_gated: boolean;
  cached: boolean;
}

export interface AccountRunResult {
  id: string;
  created_at: string;
  source_mode:
    | "target_account"
    | "inbound_lead"
    | "batch_csv"
    | "seed_demo"
    | "hubspot_auto_watcher"
    | "inbound_webhook";
  trigger_source: string;
  company_name: string;
  domain: string;
  contact_name: string | null;
  contact_email: string | null;
  contact_title: string | null;
  is_disqualified: boolean;
  disqualification_reason: string | null;
  sec_data: SecFilingData;
  estimated_revenue_usd_billions: number | null;
  signals: DetectedSignal[];
  executive_brief: ExecutiveBrief;
  score_breakdown: ScoreBreakdown;
  hubspot_sync: HubSpotSyncResult;
  slack_alert: SlackAlertResult;
  telemetry: RunTelemetry;
  collected_sources: CollectedWebSource[];
}

export interface AggregateMetrics {
  total_runs: number;
  tier1_count: number;
  tier2_count: number;
  tier3_count: number;
  avg_latency_ms: number;
  avg_cost_usd: number;
  total_cost_usd: number;
  est_analyst_hours_saved: number;
  total_verified_citations: number;
  total_dropped_citations: number;
}

export interface RunsListResponse {
  runs: AccountRunResult[];
  metrics: AggregateMetrics;
}

export interface HealthResponse {
  status: string;
  integrations: {
    sec_edgar: { status: string; user_agent_configured: boolean };
    tavily: { status: string };
    gemini: { status: string; mode: string | null; model: string | null; detail?: string };
    hubspot: { status: string; mode: string; portal_id: string | null; region: string };
    slack: { status: string; mode: string; channel: string };
  };
}

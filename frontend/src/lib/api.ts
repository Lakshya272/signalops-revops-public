import type {
  AccountRunResult,
  AutomationStatusResponse,
  HealthResponse,
  PolicyApplyResponse,
  PolicyPreviewResponse,
  RoutingPolicy,
  RunsListResponse,
} from "./types";

export const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      detail = err.detail || JSON.stringify(err);
    } catch {
      detail = await res.text();
    }
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE}/api/health`, { cache: "no-store" });
  return handleJson<HealthResponse>(res);
}

export async function fetchRuns(limit = 50): Promise<RunsListResponse> {
  const res = await fetch(`${API_BASE}/api/runs?limit=${limit}`, {
    cache: "no-store",
  });
  return handleJson<RunsListResponse>(res);
}

export async function fetchAutomationStatus(): Promise<AutomationStatusResponse> {
  const res = await fetch(`${API_BASE}/api/automation/status`, {
    cache: "no-store",
  });
  return handleJson<AutomationStatusResponse>(res);
}

export async function toggleWatcher(
  enabled: boolean,
  pollIntervalSeconds?: number
): Promise<AutomationStatusResponse> {
  const res = await fetch(`${API_BASE}/api/automation/watcher`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      enabled,
      ...(pollIntervalSeconds ? { poll_interval_seconds: pollIntervalSeconds } : {}),
    }),
  });
  return handleJson<AutomationStatusResponse>(res);
}

export async function pollWatcherNow(): Promise<{
  processed_count: number;
  status: AutomationStatusResponse;
}> {
  const res = await fetch(`${API_BASE}/api/automation/poll-now`, {
    method: "POST",
  });
  return handleJson(res);
}

export interface InboundWebhookInput {
  name?: string;
  email?: string;
  title?: string;
  company?: string;
  domain?: string;
  source?: string;
}

export async function sendInboundWebhook(
  payload: InboundWebhookInput
): Promise<AccountRunResult> {
  const res = await fetch(`${API_BASE}/api/webhooks/inbound`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<AccountRunResult>(res);
}

export async function fetchPolicy(): Promise<RoutingPolicy> {
  const res = await fetch(`${API_BASE}/api/policy`, { cache: "no-store" });
  return handleJson<RoutingPolicy>(res);
}

export async function previewPolicy(
  candidate: RoutingPolicy
): Promise<PolicyPreviewResponse> {
  const res = await fetch(`${API_BASE}/api/policy/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(candidate),
  });
  return handleJson<PolicyPreviewResponse>(res);
}

export async function applyPolicy(
  candidate: RoutingPolicy
): Promise<PolicyApplyResponse> {
  const res = await fetch(`${API_BASE}/api/policy/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(candidate),
  });
  return handleJson<PolicyApplyResponse>(res);
}

export interface AnalyzePayload {
  company_name: string;
  domain?: string;
  contact_name?: string;
  contact_email?: string;
  contact_title?: string;
  force_refresh?: boolean;
  notify_slack?: boolean;
  sync_hubspot?: boolean;
  source_mode?: "target_account" | "inbound_lead" | "batch_csv" | "seed_demo";
}

export async function analyzeAccount(
  payload: AnalyzePayload
): Promise<AccountRunResult> {
  const res = await fetch(`${API_BASE}/api/analyze/account`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<AccountRunResult>(res);
}

export interface BatchAccountInput {
  company_name: string;
  domain?: string;
  contact_name?: string;
  contact_email?: string;
  contact_title?: string;
}

export async function analyzeBatchJson(
  accounts: BatchAccountInput[],
  options: { force_refresh?: boolean; notify_slack?: boolean } = {}
): Promise<AccountRunResult[]> {
  const res = await fetch(`${API_BASE}/api/analyze/batch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      accounts,
      force_refresh: options.force_refresh ?? false,
      notify_slack: options.notify_slack ?? false,
      sync_hubspot: true,
    }),
  });
  return handleJson<AccountRunResult[]>(res);
}

export async function analyzeBatchCsv(
  file: File,
  options: { force_refresh?: boolean; notify_slack?: boolean } = {}
): Promise<AccountRunResult[]> {
  const form = new FormData();
  form.append("file", file);
  form.append("force_refresh", String(options.force_refresh ?? false));
  form.append("notify_slack", String(options.notify_slack ?? false));
  form.append("sync_hubspot", "true");

  const res = await fetch(`${API_BASE}/api/analyze/batch`, {
    method: "POST",
    body: form,
  });
  return handleJson<AccountRunResult[]>(res);
}

export async function seedDemo(forceRefresh = false): Promise<RunsListResponse> {
  const res = await fetch(
    `${API_BASE}/api/seed-demo?force_refresh=${forceRefresh}&notify_slack=false`,
    { method: "POST" }
  );
  return handleJson<RunsListResponse>(res);
}

export async function resyncHubspot(runId: string): Promise<AccountRunResult> {
  const res = await fetch(`${API_BASE}/api/runs/${runId}/sync-hubspot`, {
    method: "POST",
  });
  return handleJson<AccountRunResult>(res);
}

export async function notifySlack(runId: string): Promise<AccountRunResult> {
  const res = await fetch(`${API_BASE}/api/runs/${runId}/notify-slack`, {
    method: "POST",
  });
  return handleJson<AccountRunResult>(res);
}

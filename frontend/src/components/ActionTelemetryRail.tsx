"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  Link2,
  RefreshCw,
  Send,
  Terminal,
} from "lucide-react";
import type { AccountRunResult } from "@/lib/types";

interface ActionTelemetryRailProps {
  run: AccountRunResult | null;
  resyncing: boolean;
  sendingSlack: boolean;
  onResyncHubspot: (runId: string) => Promise<void>;
  onNotifySlack: (runId: string) => Promise<void>;
}

function formatActionLabel(action: string | null) {
  if (!action) return "Not synced";
  if (action === "created") return "Created";
  if (action === "updated") return "Updated (Deduplicated)";
  if (action === "skipped_non_icp") return "Company Skipped (Non-ICP)";
  return action;
}

export function ActionTelemetryRail({
  run,
  resyncing,
  sendingSlack,
  onResyncHubspot,
  onNotifySlack,
}: ActionTelemetryRailProps) {
  const [showRawJson, setShowRawJson] = useState(false);

  if (!run) {
    return (
      <aside className="space-y-4">
        <div className="rounded-lg border border-[#E6E5E0] bg-white p-4 text-xs text-[#82807A]">
          HubSpot CRM sync, Slack Block Kit preview, and run telemetry will
          appear here when an account is selected.
        </div>
      </aside>
    );
  }

  const hs = run.hubspot_sync;
  const sl = run.slack_alert;
  const tel = run.telemetry;
  const crmUrl = hs.hubspot_company_url || hs.hubspot_contact_url;

  const displayedProps: [string, unknown][] = [
    ...Object.entries(hs.properties_written || {}).filter(
      ([k]) =>
        ![
          "revops_signal_summary",
          "revops_buying_hook",
        ].includes(k)
    ),
    ...Object.entries(hs.contact_properties_written || {}).filter(
      ([k]) =>
        ["revops_lead_status", "revops_routing_queue", "email"].includes(k)
    ),
  ];

  const revStr =
    run.estimated_revenue_usd_billions !== null
      ? `$${run.estimated_revenue_usd_billions.toFixed(2)}B`
      : "Unverified / Private";

  return (
    <aside className="space-y-4">
      {/* 1. HubSpot CRM Sync Card */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
            HubSpot CRM Sync
          </h3>
          <span
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
              hs.mode === "live"
                ? "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]"
                : hs.mode === "dry_run"
                  ? "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]"
                  : "border-[#F1CDD2] bg-[#FDF0F2] text-[#8C2D3A]"
            }`}
          >
            {hs.mode === "live" ? (
              <CheckCircle2 className="h-3 w-3" />
            ) : (
              <Clock className="h-3 w-3" />
            )}
            <span>
              {hs.mode === "live"
                ? "Live NA2"
                : hs.mode === "dry_run"
                  ? "Dry Run"
                  : hs.mode}
            </span>
          </span>
        </div>

        {/* Action Summary Badges */}
        <div className="mt-3 flex flex-wrap gap-1.5">
          {hs.company_action && (
            <span className="rounded border border-[#E6E5E0] bg-[#FAFAF8] px-2 py-0.5 font-mono text-[10px] font-medium text-[#141413]">
              Company: {formatActionLabel(hs.company_action)}
            </span>
          )}
          {hs.contact_action && (
            <span className="rounded border border-[#E6E5E0] bg-[#FAFAF8] px-2 py-0.5 font-mono text-[10px] font-medium text-[#141413]">
              Contact: {formatActionLabel(hs.contact_action)}
            </span>
          )}
          {hs.associated && (
            <span className="inline-flex items-center gap-1 rounded border border-[#C7E6D1] bg-[#EAF5EE] px-2 py-0.5 font-mono text-[10px] font-medium text-[#165B33]">
              <Link2 className="h-2.5 w-2.5" />
              <span>Associated (v4)</span>
            </span>
          )}
        </div>

        {hs.error && (
          <div className="mt-2.5 rounded border border-[#F1CDD2] bg-[#FDF0F2] p-2 text-[11px] text-[#8C2D3A]">
            {hs.error}
          </div>
        )}

        {/* Written CRM Properties */}
        {displayedProps.length > 0 && (
          <div className="mt-3 overflow-hidden rounded-md border border-[#ECEBE6] bg-[#FAFAF8]">
            <div className="border-b border-[#ECEBE6] px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#82807A]">
              Properties Written
            </div>
            <div className="divide-y divide-[#ECEBE6]">
              {displayedProps.map(([key, val]) => (
                <div
                  key={key}
                  className="flex items-start justify-between gap-2 px-2.5 py-1.5 text-[11px]"
                >
                  <span className="shrink-0 font-mono text-[#5C5B57]">
                    {key}
                  </span>
                  <span className="truncate text-right font-mono font-medium text-[#141413]">
                    {String(val)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* HubSpot CTAs */}
        <div className="mt-3 flex items-center gap-2">
          {crmUrl ? (
            <a
              href={crmUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[#141413] px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-[#2B2B29]"
            >
              <span>Open Live Record in HubSpot</span>
              <ExternalLink className="h-3.5 w-3.5" />
            </a>
          ) : (
            <div className="flex-1 rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 text-center text-[11px] text-[#82807A]">
              No live CRM record URL
            </div>
          )}

          <button
            type="button"
            disabled={resyncing}
            onClick={() => onResyncHubspot(run.id)}
            title="Re-sync structured fields to HubSpot CRM"
            className="inline-flex items-center gap-1 rounded-md border border-[#E6E5E0] bg-white px-2.5 py-2 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE] disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${resyncing ? "animate-spin" : ""}`}
            />
            <span>Re-sync</span>
          </button>
        </div>

        {hs.hubspot_company_url && hs.hubspot_contact_url && (
          <div className="mt-2 text-right">
            <a
              href={hs.hubspot_contact_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-mono text-[11px] text-[#5C5B57] underline decoration-[#CFCDB8] underline-offset-2 hover:text-[#141413]"
            >
              <span>Open Associated Contact Record</span>
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        )}
      </div>

      {/* 2. Slack Block Kit Alert Card */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
            Slack Alert · #revops-account-alerts
          </h3>
          <span
            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
              sl.sent
                ? "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]"
                : sl.mode === "dry_run"
                  ? "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]"
                  : "border-[#E6E5E0] bg-[#FAFAF8] text-[#5C5B57]"
            }`}
          >
            {sl.sent ? "Delivered" : sl.mode === "dry_run" ? "Dry Run" : "Standby"}
          </span>
        </div>

        <p className="mt-1.5 text-[11px] text-[#5C5B57]">{sl.reason}</p>

        {/* Visual Block Kit Preview */}
        <div className="mt-3 rounded-md border border-[#E6E5E0] border-l-[3px] border-l-[#141413] bg-[#FAFAF8] p-3">
          <div className="text-xs font-bold text-[#141413]">
            {run.score_breakdown.tier.startsWith("Tier 1")
              ? "Tier-1 Enterprise Signal"
              : "SignalOps Account Alert"}
            : {run.company_name} ({run.score_breakdown.total_score}/100)
          </div>

          <div className="mt-2 grid grid-cols-2 gap-2 text-[11px]">
            <div>
              <div className="font-semibold text-[#5C5B57]">Revenue Scale</div>
              <div className="font-mono text-[#141413]">{revStr}</div>
            </div>
            <div>
              <div className="font-semibold text-[#5C5B57]">Routing Queue</div>
              <div className="text-[#141413]">
                {run.score_breakdown.routing_queue}
              </div>
            </div>
          </div>

          <div className="mt-2 text-[11px]">
            <div className="font-semibold text-[#5C5B57]">Recommended Play</div>
            <div className="text-[#141413]">
              {run.score_breakdown.recommended_play}
            </div>
          </div>

          {run.signals.slice(0, 2).length > 0 && (
            <div className="mt-2 space-y-1 border-t border-[#E6E5E0] pt-2 text-[11px]">
              <div className="font-semibold text-[#5C5B57]">
                Top Verified Signals
              </div>
              {run.signals.slice(0, 2).map((s, idx) => (
                <div key={idx} className="truncate text-[#141413]">
                  •{" "}
                  <a
                    href={s.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline decoration-[#CFCDB8] hover:decoration-[#141413]"
                  >
                    {s.title}
                  </a>
                </div>
              ))}
            </div>
          )}
        </div>

        <button
          type="button"
          disabled={sendingSlack}
          onClick={() => onNotifySlack(run.id)}
          className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[#E6E5E0] bg-white px-3 py-2 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE] disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5 text-[#5C5B57]" />
          <span>
            {sendingSlack
              ? "Dispatching to Slack..."
              : sl.sent
                ? "Re-send Slack Alert"
                : "Send Alert Now"}
          </span>
        </button>
      </div>

      {/* 3. Engineering Telemetry Card */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
            Engineering Telemetry
          </h3>
          {tel.model_used && (
            <span className="rounded bg-[#F4F3EE] px-1.5 py-0.5 font-mono text-[10px] text-[#3F3E3B]">
              {tel.model_used}
            </span>
          )}
        </div>

        <div className="mt-3 grid grid-cols-2 gap-2">
          <div className="rounded border border-[#ECEBE6] bg-[#FAFAF8] p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#82807A]">
              Wall-Clock Latency
            </div>
            <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-[#141413]">
              {(tel.latency_ms / 1000).toFixed(2)}s
            </div>
            <div className="font-mono text-[10px] text-[#82807A] tabular-nums">
              {tel.fast_gated
                ? "Fast-gate bypass"
                : `SEC+Web ${(tel.collector_latency_ms / 1000).toFixed(1)}s · LLM ${(tel.llm_latency_ms / 1000).toFixed(1)}s`}
            </div>
          </div>

          <div className="rounded border border-[#ECEBE6] bg-[#FAFAF8] p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#82807A]">
              Run Cost (USD)
            </div>
            <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-[#165B33]">
              ${tel.estimated_cost_usd.toFixed(4)}
            </div>
            <div className="font-mono text-[10px] text-[#82807A] tabular-nums">
              vs. ~$200 (4h analyst)
            </div>
          </div>

          <div className="rounded border border-[#ECEBE6] bg-[#FAFAF8] p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#82807A]">
              Citations Verified
            </div>
            <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-[#141413]">
              {tel.verified_citations_count}
              <span className="text-xs font-normal text-[#82807A]">
                {" "}
                / {tel.dropped_unverified_count} unverified
                {(tel.dropped_stale_count ?? 0) > 0
                  ? ` · ${tel.dropped_stale_count} stale`
                  : ""}
              </span>
            </div>
            <div className="font-mono text-[10px] text-[#82807A] tabular-nums">
              {tel.collected_urls_count} source URLs indexed
            </div>
          </div>

          <div className="rounded border border-[#ECEBE6] bg-[#FAFAF8] p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#82807A]">
              Token Usage
            </div>
            <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-[#141413]">
              {tel.total_tokens.toLocaleString()}
            </div>
            <div className="font-mono text-[10px] text-[#82807A] tabular-nums">
              {tel.prompt_tokens.toLocaleString()} in ·{" "}
              {tel.output_tokens.toLocaleString()} out
            </div>
          </div>
        </div>

        {/* Expandable Raw JSON Audit Viewer */}
        <div className="mt-3 border-t border-[#F0EFEA] pt-3">
          <button
            type="button"
            onClick={() => setShowRawJson((prev) => !prev)}
            className="flex w-full items-center justify-between text-xs font-medium text-[#3F3E3B] hover:text-[#141413]"
          >
            <span className="inline-flex items-center gap-1.5">
              <Terminal className="h-3.5 w-3.5 text-[#5C5B57]" />
              <span>Raw JSON Audit Payload</span>
            </span>
            {showRawJson ? (
              <ChevronDown className="h-3.5 w-3.5 text-[#82807A]" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-[#82807A]" />
            )}
          </button>

          {showRawJson && (
            <pre className="mt-2 max-h-64 overflow-auto rounded-md border border-[#E6E5E0] bg-[#FAFAF8] p-2.5 font-mono text-[10px] leading-relaxed text-[#3F3E3B]">
              {JSON.stringify(run, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </aside>
  );
}

"use client";

import React from "react";
import { BookOpen, Database, RefreshCw, Sliders } from "lucide-react";
import type {
  AggregateMetrics,
  HealthResponse,
  RoutingPolicy,
} from "@/lib/types";

interface TopBarProps {
  health: HealthResponse | null;
  metrics: AggregateMetrics | null;
  policy: RoutingPolicy;
  seeding: boolean;
  onSeedDemo: () => void;
  onOpenHowItWorks: () => void;
  onOpenPolicy: () => void;
}

function StatusDot({
  label,
  status,
  detail,
}: {
  label: string;
  status: string | undefined;
  detail?: string;
}) {
  const isLive = status === "connected" || status === "ok";
  const isDry = status === "dry_run";
  const dotClass = isLive
    ? "bg-[#1A7431]"
    : isDry
      ? "bg-[#B7791F]"
      : status
        ? "bg-[#B8323F]"
        : "bg-[#B4B2AA]";

  return (
    <div
      title={detail || `${label}: ${status || "checking..."}`}
      className="inline-flex items-center gap-1.5 rounded-full border border-[#E6E5E0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#3F3E3B]"
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
      <span>{label}</span>
    </div>
  );
}

export function TopBar({
  health,
  metrics,
  policy,
  seeding,
  onSeedDemo,
  onOpenHowItWorks,
  onOpenPolicy,
}: TopBarProps) {
  const ints = health?.integrations;
  const totalCitations =
    (metrics?.total_verified_citations ?? 0) +
    (metrics?.total_dropped_citations ?? 0);
  const citationPct =
    totalCitations > 0
      ? `${Math.round(((metrics?.total_verified_citations ?? 0) / totalCitations) * 100)}%`
      : "100%";

  return (
    <header className="sticky top-0 z-30 border-b border-[#E6E5E0] bg-[#FAFAF8]/95 backdrop-blur-sm">
      {/* Command Bar */}
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-7 w-7 items-center justify-center rounded-md border border-[#141413] bg-[#141413] font-mono text-xs font-semibold text-white">
            SO
          </div>
          <div className="flex flex-wrap items-baseline gap-x-2">
            <h1 className="text-[15px] font-semibold tracking-tight text-[#141413]">
              SignalOps
            </h1>
            <span className="text-xs text-[#82807A]">·</span>
            <span className="text-xs font-medium text-[#5C5B57]">
              Autonomous RevOps Intelligence &amp; Governance → HubSpot + Slack
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <StatusDot
            label="SEC EDGAR"
            status={ints?.sec_edgar.status}
            detail="Live SEC EDGAR XBRL + 10-K/8-K filings"
          />
          <StatusDot
            label="Tavily"
            status={ints?.tavily.status}
            detail="3x parallel targeted enterprise web search"
          />
          <StatusDot
            label="Gemini"
            status={ints?.gemini.status}
            detail={
              ints?.gemini.model
                ? `${ints.gemini.model} (${ints.gemini.mode})`
                : "Gemini structured synthesis"
            }
          />
          <StatusDot
            label="HubSpot CRM"
            status={ints?.hubspot.status}
            detail={
              ints?.hubspot.portal_id
                ? `Portal ${ints.hubspot.portal_id} (${ints.hubspot.region.toUpperCase()})`
                : "HubSpot CRM"
            }
          />
          <StatusDot
            label="Slack"
            status={ints?.slack.status}
            detail={ints?.slack.channel || "#revops-account-alerts"}
          />

          <div className="mx-1 hidden h-4 w-px bg-[#E6E5E0] sm:block" />

          <button
            type="button"
            onClick={onOpenPolicy}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#141413]/25 bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE]"
          >
            <Sliders className="h-3.5 w-3.5 text-[#141413]" />
            <span>Routing Policy</span>
            <span className="rounded bg-[#F4F3EE] px-1.5 py-0.5 font-mono text-[10px] text-[#5C5B57] tabular-nums">
              T1&ge;{policy.tier1_cutoff}
            </span>
          </button>

          <button
            type="button"
            onClick={onOpenHowItWorks}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E6E5E0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE]"
          >
            <BookOpen className="h-3.5 w-3.5 text-[#5C5B57]" />
            <span>How It Works</span>
          </button>

          <button
            type="button"
            onClick={onSeedDemo}
            disabled={seeding}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#141413] bg-[#141413] px-2.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-[#2B2B29] disabled:opacity-50"
          >
            {seeding ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Database className="h-3.5 w-3.5" />
            )}
            <span>{seeding ? "Seeding..." : "Seed Demo (5+1)"}</span>
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="border-t border-[#ECEBE6] bg-white">
        <div className="mx-auto grid max-w-[1600px] grid-cols-2 divide-x divide-[#ECEBE6] px-4 sm:grid-cols-5 sm:px-6">
          <div className="py-2 pr-4">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[#82807A]">
              Accounts Enriched
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-base font-semibold tabular-nums text-[#141413]">
                {metrics?.total_runs ?? 0}
              </span>
              <span className="text-[11px] text-[#5C5B57]">
                {metrics?.tier2_count ?? 0} Tier-2 · {metrics?.tier3_count ?? 0}{" "}
                Disq
              </span>
            </div>
          </div>

          <div className="px-4 py-2">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[#82807A]">
              Tier-1 Ready
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-base font-semibold tabular-nums text-[#165B33]">
                {metrics?.tier1_count ?? 0}
              </span>
              <span className="text-[11px] text-[#5C5B57]">
                score &ge; {policy.tier1_cutoff} · AE queue
              </span>
            </div>
          </div>

          <div className="px-4 py-2">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[#82807A]">
              Avg Latency
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-base font-semibold tabular-nums text-[#141413]">
                {metrics && metrics.avg_latency_ms > 0
                  ? `${(metrics.avg_latency_ms / 1000).toFixed(1)}s`
                  : "—"}
              </span>
              <span className="text-[11px] text-[#5C5B57]">
                vs. 4–6 hrs manual
              </span>
            </div>
          </div>

          <div className="px-4 py-2">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[#82807A]">
              Avg Cost / Account
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-base font-semibold tabular-nums text-[#141413]">
                {metrics && metrics.total_runs > 0
                  ? `$${metrics.avg_cost_usd.toFixed(4)}`
                  : "$0.0000"}
              </span>
              <span className="text-[11px] font-medium text-[#165B33]">
                {metrics?.est_analyst_hours_saved ?? 0}h saved
              </span>
            </div>
          </div>

          <div className="hidden px-4 py-2 sm:block">
            <div className="text-[11px] font-medium uppercase tracking-wider text-[#82807A]">
              Citation Guardrail
            </div>
            <div className="mt-0.5 flex items-baseline gap-2">
              <span className="font-mono text-base font-semibold tabular-nums text-[#141413]">
                {citationPct}
              </span>
              <span className="font-mono text-[11px] text-[#5C5B57] tabular-nums">
                {metrics?.total_verified_citations ?? 0} ok /{" "}
                {metrics?.total_dropped_citations ?? 0} dropped
              </span>
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}

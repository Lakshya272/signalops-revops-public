"use client";

import React from "react";
import { ArrowRight, ShieldCheck, X } from "lucide-react";
import type {
  AggregateMetrics,
  HealthResponse,
  RoutingPolicy,
} from "@/lib/types";

interface HowItWorksModalProps {
  open: boolean;
  onClose: () => void;
  metrics: AggregateMetrics | null;
  health: HealthResponse | null;
  policy: RoutingPolicy;
}

const PIPELINE_NODES = [
  {
    step: "01",
    title: "Zero-Touch Triggers",
    detail:
      "HubSpot Auto-Watcher (20s poll) + POST /api/webhooks/inbound + Batch CSV. Personal/student emails fast-gate in <2s ($0).",
  },
  {
    step: "02",
    title: "Async SEC + Tavily",
    detail:
      "Parallel 12s-bounded fetch of SEC EDGAR 10-K/XBRL revenue + 3 targeted Tavily queries (Exec, Legacy Debt, GCP/AI).",
  },
  {
    step: "03",
    title: "Citation & Lock Guard",
    detail:
      "2-stage Gemini synthesis + strict Python URL check + signal-locked brief guardrail (zero COBOL/GCP leakage).",
  },
  {
    step: "04",
    title: "Policy Control Plane",
    detail:
      "Configurable 4×25 deterministic Python scorer with $0 dry-run preview and selective bulk HubSpot PATCH.",
  },
  {
    step: "05",
    title: "HubSpot NA2 + Slack",
    detail:
      "Idempotent domain/email upsert (6 Company + 2 Contact custom properties, v4 Association) + Tier-1 Slack Block Kit.",
  },
];

export function HowItWorksModal({
  open,
  onClose,
  metrics,
  health,
  policy,
}: HowItWorksModalProps) {
  if (!open) return null;

  const rubricRows = [
    {
      dimension: "Revenue / Enterprise ICP Fit",
      max: `${policy.weight_revenue} pts`,
      rules:
        ">= $50B Fortune 100 = 100% · $10B–$49.9B = 92% · $1B–$9.9B = 80% · $250M–$999M = 56% · Unknown = 32% · < $250M = 20%",
    },
    {
      dimension: "Legacy Debt & Brownfield Complexity",
      max: `${policy.weight_legacy_debt} pts`,
      rules:
        "High/2+ mainframe/COBOL/SAP citations = 100% · 1 cited = 72% · $35B+ Fortune 100 brownfield baseline = 48% · $10B+ = 32% · Else 0%",
    },
    {
      dimension: "GCP Cloud & Enterprise AI",
      max: `${policy.weight_gcp_ai} pts`,
      rules:
        "Verified GCP + AI momentum = 100% · Direct GCP = 84% · High/multi-AI = 80% · Single AI = 56% · None = 0%",
    },
    {
      dimension: "Buying Window & Exec Leadership",
      max: `${policy.weight_exec_trigger} pts`,
      rules:
        "CTO/CIO/CAIO mandate + 2025/26 catalyst = 100% · 1 verified C-suite trigger = 84% · Active 2025/26 rollout window = 64% · None = 0%",
    },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/40 p-4 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <div
        className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-xl border border-[#E6E5E0] bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="sticky top-0 flex items-center justify-between border-b border-[#E6E5E0] bg-white px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-[#141413]">
              SignalOps Architecture, Guardrails &amp; Active Scoring Policy
            </h2>
            <p className="mt-0.5 text-xs text-[#5C5B57]">
              Autonomous RevOps intelligence + governance control plane for
              Techolution&apos;s $1B+ Enterprise GTM motion
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close How It Works modal"
            className="rounded-md border border-[#E6E5E0] p-1.5 text-[#5C5B57] hover:bg-[#F4F3EE] hover:text-[#141413]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-6 p-6">
          {/* (a) Pipeline Diagram */}
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
              A. Autonomous End-to-End Execution Pipeline
            </div>
            <div className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-5">
              {PIPELINE_NODES.map((node, idx) => (
                <div key={node.step} className="relative flex items-stretch">
                  <div className="flex-1 rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-3">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[10px] font-semibold text-[#82807A]">
                        STEP {node.step}
                      </span>
                      {idx < PIPELINE_NODES.length - 1 && (
                        <ArrowRight className="hidden h-3.5 w-3.5 text-[#82807A] md:block" />
                      )}
                    </div>
                    <div className="mt-1 text-xs font-semibold text-[#141413]">
                      {node.title}
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-[#5C5B57]">
                      {node.detail}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* (b) Scoring Rubric Table */}
          <div>
            <div className="flex items-center justify-between">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
                B. Deterministic 0–100 Scoring Rubric (Active Policy — Configurable in Control Plane)
              </div>
              <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[#165B33]">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>Reproducible &amp; Auditable</span>
              </span>
            </div>

            <div className="mt-2.5 overflow-hidden rounded-lg border border-[#E6E5E0]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#E6E5E0] bg-[#FAFAF8] text-[11px] font-semibold text-[#5C5B57]">
                  <tr>
                    <th className="px-3.5 py-2.5">Scoring Dimension</th>
                    <th className="px-3.5 py-2.5 font-mono">Weight</th>
                    <th className="px-3.5 py-2.5">Exact Python Thresholds</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F0EFEA] bg-white">
                  {rubricRows.map((row) => (
                    <tr key={row.dimension}>
                      <td className="px-3.5 py-2.5 font-medium text-[#141413]">
                        {row.dimension}
                      </td>
                      <td className="px-3.5 py-2.5 font-mono font-semibold text-[#141413]">
                        {row.max}
                      </td>
                      <td className="px-3.5 py-2.5 text-[#5C5B57]">
                        {row.rules}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Tier & Play Routing Summary */}
            <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <div className="rounded-md border border-[#C7E6D1] bg-[#EAF5EE] p-3">
                <div className="font-mono text-xs font-bold text-[#165B33]">
                  Score &ge; {policy.tier1_cutoff} · Tier 1 (Priority)
                </div>
                <div className="mt-1 text-[11px] text-[#1D4E31]">
                  Queue: <strong>Enterprise AE + Presales Architect</strong>.
                  Auto-dispatches Slack Block Kit alert with HubSpot NA2 link.
                </div>
              </div>
              <div className="rounded-md border border-[#F6DDA8] bg-[#FEF6E6] p-3">
                <div className="font-mono text-xs font-bold text-[#8A5300]">
                  Score {policy.tier2_cutoff}–{policy.tier1_cutoff - 1} · Tier 2
                  (Warm)
                </div>
                <div className="mt-1 text-[11px] text-[#744600]">
                  Queue: <strong>SDR Outbound Sequence</strong>. Synced to
                  HubSpot with signal-locked opener; Slack kept quiet.
                </div>
              </div>
              <div className="rounded-md border border-[#F1CDD2] bg-[#FDF0F2] p-3">
                <div className="font-mono text-xs font-bold text-[#8C2D3A]">
                  Score &lt; {policy.tier2_cutoff} · Tier 3 / Disqualified
                </div>
                <div className="mt-1 text-[11px] text-[#7A2733]">
                  Queue: <strong>Automated Marketing Nurture</strong>. Protects
                  AE speed-to-lead SLA and skips LLM spend on free emails.
                </div>
              </div>
            </div>
          </div>

          {/* (c) Live Aggregate Telemetry */}
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
              C. Live Workspace Telemetry &amp; Active Runtime
            </div>
            <div className="mt-2.5 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-3">
                <div className="text-[10px] uppercase text-[#82807A]">
                  Verified vs Dropped
                </div>
                <div className="mt-1 font-mono text-base font-bold tabular-nums text-[#165B33]">
                  {metrics?.total_verified_citations ?? 0}{" "}
                  <span className="text-xs font-normal text-[#5C5B57]">
                    / {metrics?.total_dropped_citations ?? 0} dropped
                  </span>
                </div>
              </div>
              <div className="rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-3">
                <div className="text-[10px] uppercase text-[#82807A]">
                  Avg Latency
                </div>
                <div className="mt-1 font-mono text-base font-bold tabular-nums text-[#141413]">
                  {metrics && metrics.avg_latency_ms > 0
                    ? `${(metrics.avg_latency_ms / 1000).toFixed(2)}s`
                    : "—"}
                </div>
              </div>
              <div className="rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-3">
                <div className="text-[10px] uppercase text-[#82807A]">
                  Avg Cost / Account
                </div>
                <div className="mt-1 font-mono text-base font-bold tabular-nums text-[#141413]">
                  ${(metrics?.avg_cost_usd ?? 0).toFixed(4)}
                </div>
              </div>
              <div className="rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-3">
                <div className="text-[10px] uppercase text-[#82807A]">
                  Analyst Hours Saved
                </div>
                <div className="mt-1 font-mono text-base font-bold tabular-nums text-[#165B33]">
                  {metrics?.est_analyst_hours_saved ?? 0} hrs
                </div>
              </div>
            </div>

            {health && (
              <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md border border-[#ECEBE6] bg-[#FAFAF8] px-3.5 py-2 font-mono text-[11px] text-[#5C5B57]">
                <span>
                  LLM:{" "}
                  <strong className="text-[#141413]">
                    {health.integrations.gemini.model || "n/a"}
                  </strong>{" "}
                  ({health.integrations.gemini.mode || "n/a"})
                </span>
                <span>·</span>
                <span>
                  HubSpot Portal:{" "}
                  <strong className="text-[#141413]">
                    {health.integrations.hubspot.portal_id || "dry_run"}
                  </strong>{" "}
                  ({health.integrations.hubspot.region.toUpperCase()})
                </span>
                <span>·</span>
                <span>
                  Slack:{" "}
                  <strong className="text-[#141413]">
                    {health.integrations.slack.channel}
                  </strong>
                </span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

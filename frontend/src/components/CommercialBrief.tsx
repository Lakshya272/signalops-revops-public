"use client";

import React, { useState } from "react";
import {
  Check,
  Copy,
  ExternalLink,
  FileText,
  ShieldAlert,
  ShieldCheck,
  Users,
} from "lucide-react";
import type { AccountRunResult, SignalCategory } from "@/lib/types";

interface CommercialBriefProps {
  run: AccountRunResult | null;
}

const CATEGORY_META: Record<
  SignalCategory,
  { label: string; className: string }
> = {
  legacy_debt: {
    label: "Legacy Debt / AppMod",
    className: "border-[#E6D5B8] bg-[#FBF6EC] text-[#7A4B00]",
  },
  gcp_cloud: {
    label: "GCP / Gemini Co-Sell",
    className: "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]",
  },
  exec_trigger: {
    label: "Exec / Buying Trigger",
    className: "border-[#D4D2C8] bg-[#F4F3EE] text-[#141413]",
  },
  ai_initiative: {
    label: "Enterprise AI",
    className: "border-[#CBDCEB] bg-[#EEF5FB] text-[#1B4965]",
  },
  financial_scale: {
    label: "SEC Filing Scale",
    className: "border-[#D8D7D0] bg-[#FAFAF8] text-[#3F3E3B]",
  },
};

function tierPillClasses(tier: string) {
  if (tier.startsWith("Tier 1")) {
    return "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]";
  }
  if (tier.startsWith("Tier 2")) {
    return "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]";
  }
  return "border-[#F1CDD2] bg-[#FDF0F2] text-[#8C2D3A]";
}

export function CommercialBrief({ run }: CommercialBriefProps) {
  const [copied, setCopied] = useState(false);

  if (!run) {
    return (
      <main className="flex min-h-[520px] items-center justify-center rounded-lg border border-[#E6E5E0] bg-white p-8 text-center">
        <div className="max-w-md space-y-2">
          <div className="text-sm font-semibold text-[#141413]">
            Select an account from the queue or trigger a live analysis
          </div>
          <p className="text-xs leading-relaxed text-[#5C5B57]">
            SignalOps collects live SEC EDGAR 10-K financials and targeted
            enterprise web signals, verifies every citation URL verbatim, scores
            accounts deterministically (0–100), and syncs structured fields to
            HubSpot NA2 + Slack.
          </p>
        </div>
      </main>
    );
  }

  const handleCopyOpener = async () => {
    try {
      await navigator.clipboard.writeText(run.executive_brief.tailored_opener);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard fallback ignored
    }
  };

  const score = run.score_breakdown.total_score;
  const revLabel =
    run.estimated_revenue_usd_billions !== null
      ? `$${run.estimated_revenue_usd_billions.toFixed(2)}B Revenue`
      : "Private / Revenue Unreported";

  return (
    <main className="space-y-4">
      {/* Account Executive Header Card */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-semibold tracking-tight text-[#141413]">
                {run.company_name}
              </h2>
              {run.sec_data.ticker && (
                <span className="rounded border border-[#E6E5E0] bg-[#FAFAF8] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#3F3E3B]">
                  {run.sec_data.ticker}
                </span>
              )}
              <span className="font-mono text-xs text-[#82807A]">
                {run.domain}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#5C5B57]">
              <span className="font-mono font-medium text-[#141413] tabular-nums">
                {revLabel}
              </span>
              {run.sec_data.sic_description && (
                <>
                  <span className="text-[#CFCDB8]">·</span>
                  <span>{run.sec_data.sic_description}</span>
                </>
              )}
              {run.sec_data.cik && (
                <>
                  <span className="text-[#CFCDB8]">·</span>
                  <span className="font-mono text-[11px] text-[#82807A]">
                    CIK {run.sec_data.cik}
                  </span>
                </>
              )}
            </div>

            {run.contact_email && (
              <div className="mt-2 inline-flex flex-wrap items-center gap-1.5 rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-2.5 py-1 text-xs text-[#3F3E3B]">
                <span className="font-medium text-[#141413]">
                  Inbound Lead:
                </span>
                <span>{run.contact_name || "Unnamed Contact"}</span>
                {run.contact_title && (
                  <span className="text-[#5C5B57]">({run.contact_title})</span>
                )}
                <span className="font-mono text-[11px] text-[#5C5B57]">
                  {run.contact_email}
                </span>
              </div>
            )}
          </div>

          {/* Score + Tier Readout */}
          <div className="flex items-center gap-4 rounded-lg border border-[#ECEBE6] bg-[#FAFAF8] px-4 py-2.5">
            <div className="text-right">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-[#82807A]">
                Readiness Score
              </div>
              <div className="mt-0.5 font-mono text-2xl font-bold leading-none tabular-nums text-[#141413]">
                {score}
                <span className="text-sm font-normal text-[#82807A]">/100</span>
              </div>
            </div>
            <div className="h-9 w-px bg-[#E6E5E0]" />
            <div className="space-y-1">
              <span
                className={`inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${tierPillClasses(
                  run.score_breakdown.tier
                )}`}
              >
                {run.score_breakdown.tier}
              </span>
              <div className="text-[11px] text-[#5C5B57]">
                Queue:{" "}
                <span className="font-medium text-[#141413]">
                  {run.score_breakdown.routing_queue}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Play Pill Row */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#F0EFEA] pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
              Recommended Techolution Play
            </span>
            <span className="rounded-md border border-[#141413]/15 bg-[#F4F3EE] px-2.5 py-1 text-xs font-semibold text-[#141413]">
              {run.score_breakdown.recommended_play}
            </span>
          </div>
          {run.telemetry.cached ? (
            <span className="font-mono text-[11px] text-[#82807A]">
              Served from SQLite cache
            </span>
          ) : (
            <span className="rounded border border-[#E6E5E0] bg-[#FAFAF8] px-2 py-0.5 font-mono text-[10px] text-[#5C5B57]">
              trigger: {run.trigger_source || run.source_mode}
            </span>
          )}
        </div>

        {/* Fast-Gate Disqualification Banner */}
        {run.is_disqualified && (
          <div className="mt-3 flex items-start gap-2.5 rounded-md border border-[#F1CDD2] bg-[#FDF0F2] px-3.5 py-2.5 text-xs text-[#8C2D3A]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <div className="font-semibold">
                Fast-Gated Non-ICP Lead (&lt;2s · $0.00 LLM/Search Spend)
              </div>
              <div className="mt-0.5 text-[#7A2733]">
                {run.disqualification_reason} Contact status synced to HubSpot
                CRM for Automated Marketing Nurture; Enterprise AE queue & Slack
                kept clean.
              </div>
            </div>
          </div>
        )}
      </div>

      {/* 4-Bar Transparent Deterministic Score Breakdown */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
            Deterministic 0–100 Score Breakdown (Pure Python Math)
          </h3>
          <span className="font-mono text-xs font-semibold tabular-nums text-[#141413]">
            {score} / 100 pts
          </span>
        </div>

        <div className="mt-3.5 grid grid-cols-1 gap-3.5 sm:grid-cols-2">
          {run.score_breakdown.components.map((comp) => {
            const pct = Math.round((comp.points / comp.max_points) * 100);
            const barColor =
              pct >= 75
                ? "bg-[#165B33]"
                : pct >= 40
                  ? "bg-[#B7791F]"
                  : "bg-[#9E9C94]";

            return (
              <div
                key={comp.key}
                className="rounded-md border border-[#ECEBE6] bg-[#FAFAF8] p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[#141413]">
                    {comp.label}
                  </span>
                  <span className="font-mono text-xs font-semibold tabular-nums text-[#141413]">
                    {comp.points}{" "}
                    <span className="font-normal text-[#82807A]">
                      / {comp.max_points}
                    </span>
                  </span>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[#E6E5E0]">
                  <div
                    className={`h-full rounded-full transition-all ${barColor}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-[#5C5B57]">
                  {comp.rationale}
                </p>
              </div>
            );
          })}
        </div>
      </div>

      {/* 5-Minute Commercial Brief */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-5 space-y-4">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
          5-Minute Commercial Brief
        </h3>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
              The &ldquo;So What&rdquo;
            </div>
            <p className="mt-1.5 text-[13px] leading-relaxed text-[#141413]">
              {run.executive_brief.so_what}
            </p>
          </div>

          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
              Why Now
            </div>
            <p className="mt-1.5 text-[13px] leading-relaxed text-[#141413]">
              {run.executive_brief.why_now}
            </p>
          </div>
        </div>

        {/* Buying Committee */}
        <div className="border-t border-[#F0EFEA] pt-3.5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#82807A]">
            <Users className="h-3.5 w-3.5" />
            <span>Target Buying Committee</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {run.executive_brief.buying_committee_roles.map((role) => (
              <span
                key={role}
                className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-2.5 py-1 text-xs font-medium text-[#141413]"
              >
                {role}
              </span>
            ))}
          </div>
        </div>

        {/* Outreach Hook */}
        <div className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#5C5B57]">
              AE Outreach Hook (Ready to Send)
            </span>
            <button
              type="button"
              onClick={handleCopyOpener}
              className="inline-flex items-center gap-1 rounded border border-[#E6E5E0] bg-white px-2 py-1 text-[11px] font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE]"
            >
              {copied ? (
                <>
                  <Check className="h-3 w-3 text-[#165B33]" />
                  <span className="text-[#165B33]">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3 text-[#5C5B57]" />
                  <span>Copy Opener</span>
                </>
              )}
            </button>
          </div>
          <p className="mt-2 text-[13px] leading-relaxed text-[#141413]">
            {run.executive_brief.tailored_opener}
          </p>
        </div>
      </div>

      {/* Grounded Evidence Ledger */}
      <div className="rounded-lg border border-[#E6E5E0] bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
              Grounded Evidence Ledger
            </h3>
            <span className="inline-flex items-center gap-1 rounded-full border border-[#C7E6D1] bg-[#EAF5EE] px-2 py-0.5 font-mono text-[10px] font-semibold text-[#165B33] tabular-nums">
              <ShieldCheck className="h-3 w-3" />
              {run.telemetry.verified_citations_count} verified ·{" "}
              {run.telemetry.dropped_unverified_count} dropped
            </span>
          </div>
          {run.sec_data.recent_filings.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {run.sec_data.recent_filings.slice(0, 3).map((f) => (
                <a
                  key={f.url}
                  href={f.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 rounded border border-[#E6E5E0] bg-[#FAFAF8] px-2 py-0.5 font-mono text-[10px] font-medium text-[#141413] hover:border-[#141413]"
                >
                  <FileText className="h-3 w-3 text-[#5C5B57]" />
                  <span>
                    SEC {f.form} ({f.filing_date})
                  </span>
                  <ExternalLink className="h-2.5 w-2.5 text-[#82807A]" />
                </a>
              ))}
            </div>
          )}
        </div>

        {run.signals.length === 0 ? (
          <p className="mt-3 text-xs text-[#82807A]">
            {run.is_disqualified
              ? "No external web or SEC sources queried because the lead was fast-gated as Non-ICP."
              : "No verified external citations returned for this account."}
          </p>
        ) : (
          <div className="mt-3.5 divide-y divide-[#F0EFEA] rounded-md border border-[#ECEBE6]">
            {run.signals.map((sig, idx) => {
              const meta = CATEGORY_META[sig.category] || {
                label: sig.category,
                className: "border-[#E6E5E0] bg-[#FAFAF8] text-[#3F3E3B]",
              };
              return (
                <div
                  key={`${sig.source_url}-${idx}`}
                  className="p-3.5 transition-colors hover:bg-[#FAFAF8]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${meta.className}`}
                      >
                        {meta.label}
                      </span>
                      <span className="rounded bg-[#F4F3EE] px-1.5 py-0.5 font-mono text-[10px] text-[#5C5B57]">
                        {sig.confidence} confidence
                      </span>
                      {sig.date && (
                        <span className="font-mono text-[10px] text-[#82807A]">
                          {sig.date}
                        </span>
                      )}
                    </div>

                    <a
                      href={sig.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-[#141413] underline decoration-[#CFCDB8] underline-offset-2 hover:decoration-[#141413]"
                    >
                      <span>{sig.source_domain || "View Source"}</span>
                      <ExternalLink className="h-3 w-3 text-[#5C5B57]" />
                    </a>
                  </div>

                  <div className="mt-1.5 text-[13px] font-semibold text-[#141413]">
                    {sig.title}
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-[#5C5B57]">
                    {sig.evidence_snippet}
                  </p>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </main>
  );
}

"use client";

import React, { useEffect, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Loader2,
  RotateCcw,
  Sliders,
  X,
} from "lucide-react";
import { applyPolicy, previewPolicy } from "@/lib/api";
import type {
  PolicyApplyResponse,
  PolicyPreviewResponse,
  RoutingPolicy,
} from "@/lib/types";

interface PolicyDrawerProps {
  open: boolean;
  activePolicy: RoutingPolicy;
  onClose: () => void;
  onPolicyApplied: (res: PolicyApplyResponse) => Promise<void>;
}

const DEFAULT_POLICY: RoutingPolicy = {
  tier1_cutoff: 82,
  tier2_cutoff: 55,
  weight_revenue: 25,
  weight_legacy_debt: 25,
  weight_gcp_ai: 25,
  weight_exec_trigger: 25,
};

function shortTier(tier: string) {
  if (tier.startsWith("Tier 1")) return "Tier 1";
  if (tier.startsWith("Tier 2")) return "Tier 2";
  return "Tier 3";
}

function tierBadgeClass(tier: string) {
  if (tier.startsWith("Tier 1")) {
    return "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]";
  }
  if (tier.startsWith("Tier 2")) {
    return "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]";
  }
  return "border-[#F1CDD2] bg-[#FDF0F2] text-[#8C2D3A]";
}

export function PolicyDrawer({
  open,
  activePolicy,
  onClose,
  onPolicyApplied,
}: PolicyDrawerProps) {
  const [draft, setDraft] = useState<RoutingPolicy>(activePolicy);
  const [preview, setPreview] = useState<PolicyPreviewResponse | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [applyBanner, setApplyBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setDraft(activePolicy);
      setApplyBanner(null);
      setError(null);
    }
  }, [open, activePolicy]);

  // Live $0 pure-Python dry-run preview whenever draft sliders move
  useEffect(() => {
    if (!open) return;
    if (draft.tier2_cutoff >= draft.tier1_cutoff) {
      setError("Tier-2 cutoff must stay strictly below Tier-1 cutoff.");
      return;
    }
    setError(null);
    const timer = setTimeout(() => {
      setPreviewing(true);
      void previewPolicy(draft)
        .then(setPreview)
        .catch((err) =>
          setError(err instanceof Error ? err.message : "Preview failed")
        )
        .finally(() => setPreviewing(false));
    }, 120);
    return () => clearTimeout(timer);
  }, [open, draft]);

  if (!open) return null;

  const weightSum =
    draft.weight_revenue +
    draft.weight_legacy_debt +
    draft.weight_gcp_ai +
    draft.weight_exec_trigger;

  const handleApply = async () => {
    if (draft.tier2_cutoff >= draft.tier1_cutoff) return;
    setApplying(true);
    setError(null);
    setApplyBanner(null);
    try {
      const res = await applyPolicy(draft);
      await onPolicyApplied(res);
      setPreview(res.preview);
      setApplyBanner(
        `Policy saved. Patched ${res.hubspot_updated_count} changed HubSpot CRM record(s) in NA2.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply policy");
    } finally {
      setApplying(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/35 backdrop-blur-[1px]"
      onClick={onClose}
    >
      <div
        className="flex h-full w-full max-w-xl flex-col border-l border-[#E6E5E0] bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#E6E5E0] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-md border border-[#E6E5E0] bg-[#FAFAF8]">
              <Sliders className="h-3.5 w-3.5 text-[#141413]" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-[#141413]">
                RevOps Routing Policy Control Plane
              </h2>
              <p className="text-[11px] text-[#5C5B57]">
                Live rule tuning · $0 pure-Python dry-run · Selective HubSpot
                PATCH
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close Routing Policy drawer"
            className="rounded-md border border-[#E6E5E0] p-1.5 text-[#5C5B57] hover:bg-[#F4F3EE] hover:text-[#141413]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {/* Cutoffs */}
          <div className="rounded-lg border border-[#E6E5E0] bg-[#FAFAF8] p-4 space-y-3.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#5C5B57]">
                Tier Thresholds
              </span>
              <button
                type="button"
                onClick={() => setDraft(DEFAULT_POLICY)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-[#5C5B57] hover:text-[#141413]"
              >
                <RotateCcw className="h-3 w-3" />
                <span>Reset 4×25 defaults</span>
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[#141413]">
                    Tier-1 Priority Cutoff (AE Queue + Slack Alert)
                  </span>
                  <span className="font-mono font-bold tabular-nums text-[#165B33]">
                    &ge; {draft.tier1_cutoff} pts
                  </span>
                </div>
                <input
                  type="range"
                  min={60}
                  max={95}
                  value={draft.tier1_cutoff}
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      tier1_cutoff: Number(e.target.value),
                    }))
                  }
                  className="mt-1.5 w-full accent-[#141413]"
                />
              </div>

              <div>
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[#141413]">
                    Tier-2 Warm Cutoff (SDR Outbound Sequence)
                  </span>
                  <span className="font-mono font-bold tabular-nums text-[#8A5300]">
                    &ge; {draft.tier2_cutoff} pts
                  </span>
                </div>
                <input
                  type="range"
                  min={30}
                  max={75}
                  value={draft.tier2_cutoff}
                  onChange={(e) =>
                    setDraft((d) => ({
                      ...d,
                      tier2_cutoff: Number(e.target.value),
                    }))
                  }
                  className="mt-1.5 w-full accent-[#141413]"
                />
              </div>
            </div>
          </div>

          {/* 4x25 Signal Weights */}
          <div className="rounded-lg border border-[#E6E5E0] bg-white p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#5C5B57]">
                Deterministic Signal Weights
              </span>
              <span className="font-mono text-[11px] tabular-nums text-[#5C5B57]">
                Sum: <strong className="text-[#141413]">{weightSum}</strong>
                {weightSum !== 100 && " (auto-normalized to 100)"}
              </span>
            </div>

            {(
              [
                ["weight_revenue", "Revenue / Enterprise ICP Fit"],
                ["weight_legacy_debt", "Legacy Debt / AppMod.AI"],
                ["weight_gcp_ai", "GCP Cloud & Enterprise AI"],
                ["weight_exec_trigger", "Buying Window / Exec Trigger"],
              ] as const
            ).map(([field, label]) => (
              <div key={field}>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-[#3F3E3B]">{label}</span>
                  <span className="font-mono font-semibold tabular-nums text-[#141413]">
                    {draft[field]} pts
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={50}
                  step={5}
                  value={draft[field]}
                  onChange={(e) =>
                    setDraft((d) => ({ ...d, [field]: Number(e.target.value) }))
                  }
                  className="mt-1 w-full accent-[#141413]"
                />
              </div>
            ))}
          </div>

          {/* Live $0 Dry-Run Impact Simulator */}
          <div className="rounded-lg border border-[#E6E5E0] bg-white p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#5C5B57]">
                $0 Dry-Run Impact Simulation
              </span>
              <div className="flex items-center gap-2">
                {previewing && (
                  <Loader2 className="h-3 w-3 animate-spin text-[#5C5B57]" />
                )}
                <span className="rounded bg-[#F4F3EE] px-2 py-0.5 font-mono text-[10px] text-[#3F3E3B] tabular-nums">
                  0 LLM calls · $0.00 · {preview?.elapsed_ms ?? 0}ms
                </span>
              </div>
            </div>

            {preview && (
              <>
                {/* Slack Delta Callout */}
                <div
                  className={`flex items-center justify-between rounded-md border px-3 py-2 text-xs font-medium ${
                    preview.slack_alert_delta_pct < 0
                      ? "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]"
                      : preview.slack_alert_delta_pct > 0
                        ? "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]"
                        : "border-[#E6E5E0] bg-[#FAFAF8] text-[#5C5B57]"
                  }`}
                >
                  <span>Projected AE Slack Impact</span>
                  <span className="font-mono font-semibold tabular-nums">
                    {preview.slack_alert_delta_label}
                  </span>
                </div>

                {/* Current vs Projected Counts */}
                <div className="grid grid-cols-3 gap-2 text-center">
                  {(
                    [
                      ["Tier 1 (AE)", "tier1", "text-[#165B33]"],
                      ["Tier 2 (SDR)", "tier2", "text-[#8A5300]"],
                      ["Tier 3 (Nurture)", "tier3", "text-[#8C2D3A]"],
                    ] as const
                  ).map(([label, key, colorClass]) => (
                    <div
                      key={key}
                      className="rounded border border-[#ECEBE6] bg-[#FAFAF8] p-2.5"
                    >
                      <div className="text-[10px] uppercase text-[#82807A]">
                        {label}
                      </div>
                      <div className="mt-1 flex items-center justify-center gap-1.5 font-mono text-sm font-bold tabular-nums">
                        <span className="text-[#82807A]">
                          {preview.current_counts[key]}
                        </span>
                        <ArrowRight className="h-3 w-3 text-[#82807A]" />
                        <span className={colorClass}>
                          {preview.projected_counts[key]}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Diff Table */}
                {preview.changed_accounts.length === 0 ? (
                  <div className="rounded border border-[#ECEBE6] bg-[#FAFAF8] px-3 py-3 text-center text-xs text-[#82807A]">
                    Adjust sliders above to preview which accounts change score
                    or routing queue.
                  </div>
                ) : (
                  <div className="overflow-hidden rounded-md border border-[#E6E5E0]">
                    <table className="w-full text-left text-[11px]">
                      <thead className="border-b border-[#E6E5E0] bg-[#FAFAF8] text-[10px] uppercase text-[#5C5B57]">
                        <tr>
                          <th className="px-2.5 py-2">Account</th>
                          <th className="px-2.5 py-2 font-mono">Score</th>
                          <th className="px-2.5 py-2">Tier Shift</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F0EFEA] bg-white">
                        {preview.changed_accounts.map((diff) => (
                          <tr key={diff.run_id}>
                            <td className="px-2.5 py-2 font-medium text-[#141413]">
                              {diff.company_name}
                            </td>
                            <td className="px-2.5 py-2 font-mono tabular-nums text-[#3F3E3B]">
                              {diff.old_score} →{" "}
                              <strong className="text-[#141413]">
                                {diff.new_score}
                              </strong>
                            </td>
                            <td className="px-2.5 py-2">
                              <div className="flex items-center gap-1">
                                <span
                                  className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${tierBadgeClass(
                                    diff.old_tier
                                  )}`}
                                >
                                  {shortTier(diff.old_tier)}
                                </span>
                                <ArrowRight className="h-3 w-3 text-[#82807A]" />
                                <span
                                  className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${tierBadgeClass(
                                    diff.new_tier
                                  )}`}
                                >
                                  {shortTier(diff.new_tier)}
                                </span>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </div>

          {error && (
            <div className="rounded-md border border-[#F1CDD2] bg-[#FDF0F2] px-3 py-2 text-xs text-[#8C2D3A]">
              {error}
            </div>
          )}

          {applyBanner && (
            <div className="flex items-center gap-2 rounded-md border border-[#C7E6D1] bg-[#EAF5EE] px-3 py-2 text-xs font-medium text-[#165B33]">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{applyBanner}</span>
            </div>
          )}
        </div>

        {/* Footer CTA */}
        <div className="border-t border-[#E6E5E0] bg-[#FAFAF8] px-5 py-3.5">
          <button
            type="button"
            disabled={applying || draft.tier2_cutoff >= draft.tier1_cutoff}
            onClick={handleApply}
            className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#141413] px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-[#2B2B29] disabled:opacity-50"
          >
            {applying && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>
              {applying
                ? "Saving Policy & Patching HubSpot..."
                : `Save Policy & Sync ${preview?.all_affected_count ?? 0} Changed Record(s) to HubSpot`}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
}

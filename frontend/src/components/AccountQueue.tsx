"use client";

import React, { useMemo, useState } from "react";
import { CheckCircle2, Clock, User } from "lucide-react";
import type { AccountRunResult } from "@/lib/types";

type QueueFilter = "all" | "tier1" | "tier2" | "disqualified";

interface AccountQueueProps {
  runs: AccountRunResult[];
  selectedId: string | null;
  onSelect: (run: AccountRunResult) => void;
}

function getTierBadgeStyle(tier: string) {
  if (tier.startsWith("Tier 1")) {
    return "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]";
  }
  if (tier.startsWith("Tier 2")) {
    return "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]";
  }
  return "border-[#F1CDD2] bg-[#FDF0F2] text-[#8C2D3A]";
}

function shortPlayName(play: string) {
  if (play.startsWith("AppMod.AI")) return "AppMod.AI";
  if (play.startsWith("Google Cloud")) return "GCP / Gemini Co-Sell";
  if (play.startsWith("Full Enterprise")) return "Enterprise AI (FEA)";
  return "Nurture / Disqualified";
}

export function AccountQueue({
  runs,
  selectedId,
  onSelect,
}: AccountQueueProps) {
  const [filter, setFilter] = useState<QueueFilter>("all");

  const counts = useMemo(() => {
    const tier1 = runs.filter((r) =>
      r.score_breakdown.tier.startsWith("Tier 1")
    ).length;
    const tier2 = runs.filter((r) =>
      r.score_breakdown.tier.startsWith("Tier 2")
    ).length;
    const disq = runs.length - tier1 - tier2;
    return { all: runs.length, tier1, tier2, disqualified: disq };
  }, [runs]);

  const filteredRuns = useMemo(() => {
    if (filter === "all") return runs;
    if (filter === "tier1") {
      return runs.filter((r) => r.score_breakdown.tier.startsWith("Tier 1"));
    }
    if (filter === "tier2") {
      return runs.filter((r) => r.score_breakdown.tier.startsWith("Tier 2"));
    }
    return runs.filter(
      (r) =>
        !r.score_breakdown.tier.startsWith("Tier 1") &&
        !r.score_breakdown.tier.startsWith("Tier 2")
    );
  }, [runs, filter]);

  const filterPills: { key: QueueFilter; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.all },
    { key: "tier1", label: "Tier 1", count: counts.tier1 },
    { key: "tier2", label: "Tier 2", count: counts.tier2 },
    { key: "disqualified", label: "Disqualified", count: counts.disqualified },
  ];

  return (
    <aside className="flex flex-col rounded-lg border border-[#E6E5E0] bg-white lg:max-h-[calc(100vh-220px)]">
      <div className="border-b border-[#ECEBE6] px-3.5 py-3">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#5C5B57]">
            Account Queue
          </h2>
          <span className="font-mono text-[11px] text-[#82807A] tabular-nums">
            {filteredRuns.length} shown
          </span>
        </div>

        <div className="mt-2.5 flex flex-wrap gap-1">
          {filterPills.map((pill) => (
            <button
              key={pill.key}
              type="button"
              onClick={() => setFilter(pill.key)}
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition-colors ${
                filter === pill.key
                  ? "bg-[#141413] text-white"
                  : "border border-[#E6E5E0] bg-[#FAFAF8] text-[#5C5B57] hover:text-[#141413]"
              }`}
            >
              <span>{pill.label}</span>
              <span
                className={`font-mono text-[10px] tabular-nums ${
                  filter === pill.key ? "text-white/80" : "text-[#82807A]"
                }`}
              >
                {pill.count}
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 divide-y divide-[#F0EFEA] overflow-y-auto">
        {filteredRuns.length === 0 ? (
          <div className="px-4 py-8 text-center text-xs text-[#82807A]">
            No accounts match this filter yet. Click{" "}
            <strong className="text-[#141413]">Seed Demo (5+1)</strong> or run an
            account above.
          </div>
        ) : (
          filteredRuns.map((run) => {
            const active = run.id === selectedId;
            const score = run.score_breakdown.total_score;
            const synced = run.hubspot_sync.mode === "live";

            return (
              <button
                key={run.id}
                type="button"
                onClick={() => onSelect(run)}
                className={`w-full px-3.5 py-3 text-left transition-colors ${
                  active
                    ? "bg-[#F4F3EE] border-l-2 border-l-[#141413]"
                    : "hover:bg-[#FAFAF8]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-semibold text-[#141413]">
                      {run.is_disqualified && run.contact_name
                        ? run.contact_name
                        : run.company_name}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 truncate font-mono text-[11px] text-[#82807A]">
                      {run.contact_email ? (
                        <>
                          <User className="h-3 w-3 shrink-0" />
                          <span className="truncate">{run.contact_email}</span>
                        </>
                      ) : (
                        <span className="truncate">{run.domain}</span>
                      )}
                    </div>
                  </div>

                  <span
                    className={`shrink-0 rounded border px-1.5 py-0.5 font-mono text-xs font-semibold tabular-nums ${getTierBadgeStyle(
                      run.score_breakdown.tier
                    )}`}
                  >
                    {score}
                  </span>
                </div>

                <div className="mt-2 flex items-center justify-between gap-2">
                  <span className="truncate rounded bg-[#F4F3EE] px-1.5 py-0.5 text-[10px] font-medium text-[#3F3E3B]">
                    {shortPlayName(run.score_breakdown.recommended_play)}
                  </span>

                  <div className="flex shrink-0 items-center gap-1 text-[10px] font-medium">
                    {synced ? (
                      <span className="inline-flex items-center gap-1 text-[#165B33]">
                        <CheckCircle2 className="h-3 w-3" />
                        <span>HubSpot</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-[#82807A]">
                        <Clock className="h-3 w-3" />
                        <span>{run.hubspot_sync.mode}</span>
                      </span>
                    )}
                  </div>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}

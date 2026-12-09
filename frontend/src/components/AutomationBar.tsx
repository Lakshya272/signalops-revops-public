"use client";

import React, { useState } from "react";
import {
  Activity,
  ChevronDown,
  ChevronUp,
  Pause,
  Play,
  Radar,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import type { AutomationStatusResponse } from "@/lib/types";

interface AutomationBarProps {
  status: AutomationStatusResponse | null;
  pollingNow: boolean;
  toggling: boolean;
  simulatorOpen: boolean;
  onToggleWatcher: () => Promise<void>;
  onPollNow: () => Promise<void>;
  onToggleSimulator: () => void;
}

function formatUtcShort(iso: string | null | undefined) {
  if (!iso) return "pending";
  // Render deterministic UTC HH:MM:SS (never locale-dependent to prevent SSR/hydration drift)
  const m = iso.match(/T(\d{2}:\d{2}:\d{2})/);
  return m ? `${m[1]} UTC` : iso;
}

export function AutomationBar({
  status,
  pollingNow,
  toggling,
  simulatorOpen,
  onToggleWatcher,
  onPollNow,
  onToggleSimulator,
}: AutomationBarProps) {
  const [feedOpen, setFeedOpen] = useState(false);

  const enabled = status?.enabled ?? true;
  const interval = status?.poll_interval_seconds ?? 20;
  const processedCount = status?.auto_processed_count ?? 0;
  const latestEvent = status?.recent_events?.[0];

  return (
    <section className="mx-auto w-full max-w-[1600px] px-4 pt-3.5 sm:px-6">
      <div className="rounded-lg border border-[#E6E5E0] bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          {/* Autonomous Engine Live Status */}
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            <div
              className={`inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs font-semibold ${
                enabled
                  ? "border-[#C7E6D1] bg-[#EAF5EE] text-[#165B33]"
                  : "border-[#F6DDA8] bg-[#FEF6E6] text-[#8A5300]"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  enabled ? "bg-[#1A7431] animate-pulse" : "bg-[#B7791F]"
                }`}
              />
              <span>
                HubSpot Auto-Watcher: {enabled ? "Active" : "Paused"}
              </span>
              <span className="font-mono text-[11px] font-normal opacity-80">
                · {enabled ? `Polling every ${interval}s` : "Standby"}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs text-[#5C5B57]">
              <span className="font-mono text-[11px] tabular-nums">
                Auto-Enriched:{" "}
                <strong className="text-[#141413]">{processedCount}</strong>
              </span>
              <span className="text-[#CFCDB8]">·</span>
              <span className="font-mono text-[11px] tabular-nums">
                Last Poll:{" "}
                <strong className="text-[#141413]">
                  {formatUtcShort(status?.last_poll_at)}
                </strong>
              </span>
              {latestEvent && (
                <>
                  <span className="hidden text-[#CFCDB8] xl:inline">·</span>
                  <span className="hidden max-w-md truncate text-[11px] text-[#5C5B57] xl:inline">
                    {latestEvent.message}
                  </span>
                </>
              )}
            </div>
          </div>

          {/* Controls */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              disabled={pollingNow}
              onClick={onPollNow}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-2.5 py-1.5 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE] disabled:opacity-50"
            >
              {pollingNow ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Radar className="h-3.5 w-3.5 text-[#5C5B57]" />
              )}
              <span>{pollingNow ? "Polling..." : "Poll Now"}</span>
            </button>

            <button
              type="button"
              disabled={toggling}
              onClick={onToggleWatcher}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#E6E5E0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE] disabled:opacity-50"
            >
              {enabled ? (
                <>
                  <Pause className="h-3.5 w-3.5 text-[#5C5B57]" />
                  <span>Pause</span>
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5 text-[#165B33]" />
                  <span>Resume</span>
                </>
              )}
            </button>

            <button
              type="button"
              onClick={() => setFeedOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#E6E5E0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] transition-colors hover:bg-[#F4F3EE]"
            >
              <Activity className="h-3.5 w-3.5 text-[#5C5B57]" />
              <span>Feed ({status?.recent_events?.length ?? 0})</span>
              {feedOpen ? (
                <ChevronUp className="h-3 w-3 text-[#82807A]" />
              ) : (
                <ChevronDown className="h-3 w-3 text-[#82807A]" />
              )}
            </button>

            <button
              type="button"
              onClick={onToggleSimulator}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                simulatorOpen
                  ? "border-[#141413] bg-[#141413] text-white"
                  : "border-[#E6E5E0] bg-white text-[#141413] hover:bg-[#F4F3EE]"
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>Test / Trigger Simulator</span>
              {simulatorOpen ? (
                <ChevronUp className="h-3 w-3" />
              ) : (
                <ChevronDown className="h-3 w-3" />
              )}
            </button>
          </div>
        </div>

        {/* Expandable Live Automation Event Feed */}
        {feedOpen && (
          <div className="border-t border-[#ECEBE6] bg-[#FAFAF8] px-4 py-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-[#82807A]">
                Autonomous RevOps Event Stream (Watcher · Webhooks · Policy Updates)
              </span>
              <span className="font-mono text-[10px] text-[#82807A]">
                GET /api/automation/status
              </span>
            </div>
            {!status?.recent_events?.length ? (
              <div className="mt-2 text-xs text-[#82807A]">
                No automation events logged yet. Add an un-enriched Company in
                HubSpot or send a POST to <code>/api/webhooks/inbound</code>.
              </div>
            ) : (
              <div className="mt-2 max-h-40 space-y-1.5 overflow-y-auto">
                {status.recent_events.slice(0, 8).map((ev, i) => (
                  <div
                    key={ev.id ?? `${ev.timestamp}-${i}`}
                    className="flex flex-wrap items-baseline gap-2 rounded border border-[#ECEBE6] bg-white px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="font-mono text-[10px] text-[#82807A] tabular-nums">
                      {formatUtcShort(ev.timestamp)}
                    </span>
                    <span className="rounded bg-[#F4F3EE] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#3F3E3B]">
                      {ev.event_type}
                    </span>
                    <span className="flex-1 text-[#141413]">{ev.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

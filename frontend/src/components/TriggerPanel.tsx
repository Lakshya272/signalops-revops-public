"use client";

import React, { useRef, useState } from "react";
import {
  ArrowRight,
  Building2,
  Check,
  Copy,
  FileSpreadsheet,
  Loader2,
  Upload,
  Webhook,
} from "lucide-react";
import {
  API_BASE,
  type AnalyzePayload,
  type BatchAccountInput,
  type InboundWebhookInput,
} from "@/lib/api";

type TriggerTab = "target" | "inbound" | "batch";

const QUICK_CHIPS = [
  { company_name: "Kroger", domain: "kroger.com" },
  { company_name: "Macy's", domain: "macys.com" },
  { company_name: "Truist Financial", domain: "truist.com" },
  { company_name: "Target", domain: "target.com" },
  { company_name: "CVS Health", domain: "cvshealth.com" },
];

const SAMPLE_BATCH_ACCOUNTS: BatchAccountInput[] = [
  { company_name: "Albertsons", domain: "albertsons.com" },
  { company_name: "Truist Financial", domain: "truist.com" },
  { company_name: "Kroger", domain: "kroger.com" },
  { company_name: "Macy's", domain: "macys.com" },
  { company_name: "Kohl's", domain: "kohls.com" },
];

const PIPELINE_STEPS = [
  "Collecting SEC & Web Signals",
  "Verifying Citations & Scoring",
  "Upserting HubSpot CRM",
  "Dispatching Slack Alert",
];

interface TriggerPanelProps {
  open: boolean;
  running: boolean;
  activeStepIndex: number;
  errorMessage: string | null;
  onRunSingle: (payload: AnalyzePayload) => Promise<void>;
  onRunInboundWebhook: (payload: InboundWebhookInput) => Promise<void>;
  onRunBatchJson: (
    accounts: BatchAccountInput[],
    notifySlack: boolean
  ) => Promise<void>;
  onRunBatchCsv: (file: File, notifySlack: boolean) => Promise<void>;
}

export function TriggerPanel({
  open,
  running,
  activeStepIndex,
  errorMessage,
  onRunSingle,
  onRunInboundWebhook,
  onRunBatchJson,
  onRunBatchCsv,
}: TriggerPanelProps) {
  const [tab, setTab] = useState<TriggerTab>("inbound");
  const [copiedCurl, setCopiedCurl] = useState(false);

  // Target Account state
  const [companyName, setCompanyName] = useState("Kroger");
  const [domain, setDomain] = useState("kroger.com");
  const [forceRefresh, setForceRefresh] = useState(false);

  // Inbound Webhook state
  const [leadName, setLeadName] = useState("Sarah Chen");
  const [leadEmail, setLeadEmail] = useState("sarah.chen@kroger.com");
  const [leadTitle, setLeadTitle] = useState("VP of Cloud & AI Platforms");
  const [leadCompany, setLeadCompany] = useState("Kroger");

  // Batch CSV state
  const [batchNotifySlack, setBatchNotifySlack] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const webhookCurl = `curl -X POST ${API_BASE}/api/webhooks/inbound \\\n  -H "Content-Type: application/json" \\\n  -d '{"name":"${leadName || "Sarah Chen"}","email":"${leadEmail || "sarah.chen@kroger.com"}","title":"${leadTitle || "VP Engineering"}","company":"${leadCompany || "Kroger"}","source":"webinar_webhook"}'`;

  const handleCopyCurl = async () => {
    try {
      await navigator.clipboard.writeText(webhookCurl);
      setCopiedCurl(true);
      setTimeout(() => setCopiedCurl(false), 1800);
    } catch {
      // Clipboard fallback ignored
    }
  };

  const handleTargetSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyName.trim() || running) return;
    await onRunSingle({
      company_name: companyName.trim(),
      domain: domain.trim() || undefined,
      force_refresh: forceRefresh,
      notify_slack: true,
      sync_hubspot: true,
      source_mode: "target_account",
    });
  };

  const handleInboundSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!leadEmail.trim() || running) return;
    await onRunInboundWebhook({
      name: leadName.trim() || undefined,
      email: leadEmail.trim(),
      title: leadTitle.trim() || undefined,
      company: leadCompany.trim() || undefined,
      source: "inbound_webhook",
    });
  };

  const handleQuickChip = async (chip: {
    company_name: string;
    domain: string;
  }) => {
    setCompanyName(chip.company_name);
    setDomain(chip.domain);
    if (running) return;
    await onRunSingle({
      company_name: chip.company_name,
      domain: chip.domain,
      force_refresh: forceRefresh,
      notify_slack: true,
      sync_hubspot: true,
      source_mode: "target_account",
    });
  };

  const handlePresetLead = async (preset: "enterprise" | "student") => {
    if (preset === "enterprise") {
      setLeadName("Sarah Chen");
      setLeadEmail("sarah.chen@kroger.com");
      setLeadTitle("VP of Enterprise Cloud Architecture");
      setLeadCompany("Kroger");
      if (!running) {
        await onRunInboundWebhook({
          name: "Sarah Chen",
          email: "sarah.chen@kroger.com",
          title: "VP of Enterprise Cloud Architecture",
          company: "Kroger",
          domain: "kroger.com",
          source: "inbound_webhook",
        });
      }
    } else {
      setLeadName("Alex Rivera");
      setLeadEmail("alex.dev@gmail.com");
      setLeadTitle("CS Undergraduate Student");
      setLeadCompany("Personal Project");
      if (!running) {
        await onRunInboundWebhook({
          name: "Alex Rivera",
          email: "alex.dev@gmail.com",
          title: "CS Undergraduate Student",
          company: "Personal Project",
          domain: "gmail.com",
          source: "inbound_webhook",
        });
      }
    }
  };

  const handleCsvUpload = async (file: File) => {
    setSelectedFile(file);
    if (!running) {
      await onRunBatchCsv(file, batchNotifySlack);
    }
  };

  if (!open && !running && !errorMessage) {
    return null;
  }

  return (
    <section className="mx-auto w-full max-w-[1600px] px-4 pt-3 sm:px-6">
      <div className="rounded-lg border border-[#E6E5E0] bg-white">
        {open && (
          <>
            {/* Tabs header */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ECEBE6] px-4 py-2">
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setTab("inbound")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    tab === "inbound"
                      ? "bg-[#141413] text-white"
                      : "text-[#5C5B57] hover:bg-[#F4F3EE] hover:text-[#141413]"
                  }`}
                >
                  <Webhook className="h-3.5 w-3.5" />
                  <span>Inbound Webhook Simulator</span>
                </button>
                <button
                  type="button"
                  onClick={() => setTab("target")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    tab === "target"
                      ? "bg-[#141413] text-white"
                      : "text-[#5C5B57] hover:bg-[#F4F3EE] hover:text-[#141413]"
                  }`}
                >
                  <Building2 className="h-3.5 w-3.5" />
                  <span>Target Account Lookup</span>
                </button>
                <button
                  type="button"
                  onClick={() => setTab("batch")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    tab === "batch"
                      ? "bg-[#141413] text-white"
                      : "text-[#5C5B57] hover:bg-[#F4F3EE] hover:text-[#141413]"
                  }`}
                >
                  <FileSpreadsheet className="h-3.5 w-3.5" />
                  <span>Batch CSV</span>
                </button>
              </div>

              {tab === "target" && (
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-[#5C5B57]">
                  <input
                    type="checkbox"
                    checked={forceRefresh}
                    onChange={(e) => setForceRefresh(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-[#C8C6BE] accent-[#141413]"
                  />
                  <span>Bypass SQLite cache (live re-fetch)</span>
                </label>
              )}
            </div>

            {/* Body */}
            <div className="px-4 py-3">
              {tab === "inbound" && (
                <div className="space-y-2.5">
                  <form
                    onSubmit={handleInboundSubmit}
                    className="grid grid-cols-1 gap-2 sm:grid-cols-5"
                  >
                    <input
                      type="text"
                      value={leadName}
                      onChange={(e) => setLeadName(e.target.value)}
                      placeholder="Full Name"
                      className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 text-xs text-[#141413] focus:border-[#141413] focus:bg-white focus:outline-none"
                    />
                    <input
                      type="email"
                      value={leadEmail}
                      onChange={(e) => setLeadEmail(e.target.value)}
                      placeholder="Work or Personal Email"
                      className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 font-mono text-xs text-[#141413] focus:border-[#141413] focus:bg-white focus:outline-none"
                    />
                    <input
                      type="text"
                      value={leadTitle}
                      onChange={(e) => setLeadTitle(e.target.value)}
                      placeholder="Job Title"
                      className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 text-xs text-[#141413] focus:border-[#141413] focus:bg-white focus:outline-none"
                    />
                    <input
                      type="text"
                      value={leadCompany}
                      onChange={(e) => setLeadCompany(e.target.value)}
                      placeholder="Company"
                      className="rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 text-xs text-[#141413] focus:border-[#141413] focus:bg-white focus:outline-none"
                    />
                    <button
                      type="submit"
                      disabled={running || !leadEmail.trim()}
                      className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[#141413] px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-[#2B2B29] disabled:opacity-50"
                    >
                      {running ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ArrowRight className="h-3.5 w-3.5" />
                      )}
                      <span>POST Webhook</span>
                    </button>
                  </form>

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] font-medium text-[#82807A]">
                        1-Click Webhook Tests:
                      </span>
                      <button
                        type="button"
                        disabled={running}
                        onClick={() => handlePresetLead("enterprise")}
                        className="rounded-md border border-[#C7E6D1] bg-[#EAF5EE] px-2.5 py-1 text-[11px] font-medium text-[#165B33] transition-colors hover:bg-[#DCF0E3] disabled:opacity-50"
                      >
                        Enterprise VP — sarah.chen@kroger.com
                      </button>
                      <button
                        type="button"
                        disabled={running}
                        onClick={() => handlePresetLead("student")}
                        className="rounded-md border border-[#F1CDD2] bg-[#FDF0F2] px-2.5 py-1 text-[11px] font-medium text-[#8C2D3A] transition-colors hover:bg-[#F9E2E6] disabled:opacity-50"
                      >
                        Non-ICP Student — alex.dev@gmail.com (&lt;2s Fast Gate)
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={handleCopyCurl}
                      className="inline-flex items-center gap-1.5 rounded border border-[#E6E5E0] bg-[#FAFAF8] px-2.5 py-1 font-mono text-[11px] text-[#3F3E3B] hover:bg-[#F4F3EE]"
                    >
                      {copiedCurl ? (
                        <>
                          <Check className="h-3 w-3 text-[#165B33]" />
                          <span className="text-[#165B33]">
                            Copied webhook curl
                          </span>
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3 text-[#5C5B57]" />
                          <span>Copy POST /api/webhooks/inbound curl</span>
                        </>
                      )}
                    </button>
                  </div>

                  <pre className="overflow-x-auto rounded-md border border-[#ECEBE6] bg-[#FAFAF8] px-3 py-2 font-mono text-[10px] leading-relaxed text-[#5C5B57]">
                    {webhookCurl}
                  </pre>
                </div>
              )}

              {tab === "target" && (
                <div className="space-y-2.5">
                  <form
                    onSubmit={handleTargetSubmit}
                    className="flex flex-col gap-2 sm:flex-row sm:items-center"
                  >
                    <input
                      type="text"
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      placeholder="Enterprise Account (e.g., Kroger, Truist Financial)"
                      className="flex-1 rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 text-sm text-[#141413] placeholder:text-[#82807A] focus:border-[#141413] focus:bg-white focus:outline-none"
                    />
                    <input
                      type="text"
                      value={domain}
                      onChange={(e) => setDomain(e.target.value)}
                      placeholder="Domain (e.g., kroger.com)"
                      className="w-full rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2 font-mono text-xs text-[#141413] placeholder:text-[#82807A] focus:border-[#141413] focus:bg-white focus:outline-none sm:w-56"
                    />
                    <button
                      type="submit"
                      disabled={running || !companyName.trim()}
                      className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[#141413] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#2B2B29] disabled:opacity-50"
                    >
                      {running ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ArrowRight className="h-3.5 w-3.5" />
                      )}
                      <span>{running ? "Enriching..." : "Analyze & Sync"}</span>
                    </button>
                  </form>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-medium text-[#82807A]">
                      Quick Fortune 500:
                    </span>
                    {QUICK_CHIPS.map((chip) => (
                      <button
                        key={chip.domain}
                        type="button"
                        disabled={running}
                        onClick={() => handleQuickChip(chip)}
                        className="rounded-full border border-[#E6E5E0] bg-[#FAFAF8] px-2.5 py-0.5 text-[11px] font-medium text-[#3F3E3B] transition-colors hover:border-[#141413] hover:bg-white disabled:opacity-50"
                      >
                        {chip.company_name}{" "}
                        <span className="font-mono text-[#82807A]">
                          ({chip.domain})
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {tab === "batch" && (
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const f = e.dataTransfer.files?.[0];
                      if (f) void handleCsvUpload(f);
                    }}
                    className="flex flex-1 items-center justify-between gap-3 rounded-md border border-dashed border-[#CFCDB8] bg-[#FAFAF8] px-3.5 py-2.5"
                  >
                    <div className="flex items-center gap-2.5">
                      <Upload className="h-4 w-4 text-[#5C5B57]" />
                      <div>
                        <div className="text-xs font-medium text-[#141413]">
                          {selectedFile
                            ? `Selected: ${selectedFile.name}`
                            : "Drop a CSV file (columns: company_name, domain) — up to 10 accounts"}
                        </div>
                        <div className="text-[11px] text-[#82807A]">
                          Bounded async concurrency (3 parallel workers)
                          persisted to SQLite + HubSpot
                        </div>
                      </div>
                    </div>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".csv,text/csv"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void handleCsvUpload(f);
                      }}
                    />
                    <button
                      type="button"
                      disabled={running}
                      onClick={() => fileInputRef.current?.click()}
                      className="rounded-md border border-[#E6E5E0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] hover:bg-[#F4F3EE] disabled:opacity-50"
                    >
                      Browse CSV
                    </button>
                  </div>

                  <div className="flex flex-col items-start gap-2 sm:items-end">
                    <button
                      type="button"
                      disabled={running}
                      onClick={() =>
                        onRunBatchJson(SAMPLE_BATCH_ACCOUNTS, batchNotifySlack)
                      }
                      className="inline-flex items-center gap-1.5 rounded-md bg-[#141413] px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-[#2B2B29] disabled:opacity-50"
                    >
                      {running ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <FileSpreadsheet className="h-3.5 w-3.5" />
                      )}
                      <span>Run Sample Fortune 500 CSV (5 Accounts)</span>
                    </button>
                    <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-[#5C5B57]">
                      <input
                        type="checkbox"
                        checked={batchNotifySlack}
                        onChange={(e) => setBatchNotifySlack(e.target.checked)}
                        className="h-3 w-3 rounded border-[#C8C6BE] accent-[#141413]"
                      />
                      <span>Auto-post Slack alerts for Tier-1 batch hits</span>
                    </label>
                  </div>
                </div>
              )}
            </div>
          </>
        )}

        {/* Live Step Indicator & Error Banner (always visible even when simulator collapsed) */}
        {(running || errorMessage) && (
          <div className="px-4 py-2.5">
            {running && (
              <div className="flex flex-wrap items-center gap-2 rounded-md border border-[#E6E5E0] bg-[#FAFAF8] px-3 py-2">
                {PIPELINE_STEPS.map((label, idx) => {
                  const done = idx < activeStepIndex;
                  const current = idx === activeStepIndex;
                  return (
                    <div key={label} className="flex items-center gap-2">
                      <div
                        className={`inline-flex items-center gap-1.5 text-[11px] font-medium ${
                          done
                            ? "text-[#165B33]"
                            : current
                              ? "text-[#141413]"
                              : "text-[#82807A]"
                        }`}
                      >
                        {done ? (
                          <Check className="h-3.5 w-3.5 text-[#165B33]" />
                        ) : current ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-[#141413]" />
                        ) : (
                          <span className="h-1.5 w-1.5 rounded-full bg-[#CFCDB8]" />
                        )}
                        <span>{label}</span>
                      </div>
                      {idx < PIPELINE_STEPS.length - 1 && (
                        <span className="text-[#CFCDB8]">→</span>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {errorMessage && (
              <div className="mt-2 rounded-md border border-[#F1CDD2] bg-[#FDF0F2] px-3 py-2 text-xs text-[#8C2D3A]">
                {errorMessage}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

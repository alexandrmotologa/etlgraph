"use client";

import {
  AlertCircle,
  Check,
  FileSpreadsheet,
  Loader2,
  PauseCircle,
  Play,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ColumnMapper } from "./ColumnMapper";
import { ExportMenu } from "./ExportMenu";
import { PipelineBar, type PipelineNodeId, type PipelineNodeStatus } from "./PipelineBar";
import { RowDiffGrid } from "./RowDiffGrid";
import {
  commitBatch,
  fetchDatasets,
  fetchHealth,
  fetchSchemas,
  previewBatch,
  streamAnalyzeDataset,
  streamUploadFile,
} from "@/lib/api";
import type {
  AnalysisResponse,
  AnomalyPolicyAction,
  DateLocaleOption,
  DemoDataset,
  HealthResponse,
  TargetSchemaSpec,
} from "@/lib/types";

const INITIAL_NODE_STATUSES: Record<PipelineNodeId, PipelineNodeStatus> = {
  profile_schema: "idle",
  propose_mapping: "idle",
  normalize_and_audit: "idle",
  hitl_gate: "idle",
  atomic_pg_commit: "idle",
};

const POLICY_OPTIONS: { value: AnomalyPolicyAction; label: string }[] = [
  { value: "quarantine", label: "Quarantine" },
  { value: "auto_fix", label: "Auto-Fix" },
  { value: "skip_duplicate", label: "Skip Duplicate" },
  { value: "keep_flagged", label: "Keep Flagged" },
];

export function StudioClient() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [schemas, setSchemas] = useState<TargetSchemaSpec[]>([]);
  const [datasets, setDatasets] = useState<DemoDataset[]>([]);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);

  const [selectedSchemaId, setSelectedSchemaId] = useState("invoices");
  const [dateLocale, setDateLocale] = useState<DateLocaleOption>("auto");
  const [activeDatasetId, setActiveDatasetId] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isPreviewing, setIsPreviewing] = useState(false);
  const [isCommitting, setIsCommitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [nodeStatuses, setNodeStatuses] = useState(INITIAL_NODE_STATUSES);
  const [timings, setTimings] = useState<Record<string, number>>({});
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [overrides, setOverrides] = useState<Record<string, string | null>>({});
  const [policies, setPolicies] = useState<Record<string, AnomalyPolicyAction>>({});
  const [reviewerNote, setReviewerNote] = useState("");
  const [committedState, setCommittedState] = useState<{
    batchId: string;
    filename: string;
    cleanRows: number;
    quarantinedRows: number;
    duplicatesSkipped: number;
  } | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([fetchSchemas(), fetchDatasets(), fetchHealth()])
      .then(([s, d, h]) => {
        if (!active) return;
        setSchemas(s);
        setDatasets(d);
        setHealth(h);
        if (s.length) {
          setSelectedSchemaId((curr) =>
            s.some((item) => item.id === curr) ? curr : s[0].id,
          );
        }
      })
      .catch((err) => {
        if (!active) return;
        setBootError(err instanceof Error ? err.message : "Failed to reach API.");
      })
      .finally(() => {
        if (active) setBootLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const activeSchema = useMemo(
    () => schemas.find((s) => s.id === (analysis?.target_schema || selectedSchemaId)) || schemas[0],
    [schemas, analysis?.target_schema, selectedSchemaId],
  );

  const resetRunState = () => {
    setErrorMsg(null);
    setCommittedState(null);
    setOverrides({});
    setReviewerNote("");
    setTimings({});
    setNodeStatuses({
      profile_schema: "running",
      propose_mapping: "idle",
      normalize_and_audit: "idle",
      hitl_gate: "idle",
      atomic_pg_commit: "idle",
    });
  };

  const makeStreamCallbacks = () => ({
    onNodeCompleted: (node: string, durationMs: number) => {
      setTimings((prev) => ({ ...prev, [node]: durationMs }));
      setNodeStatuses((prev) => {
        const next = { ...prev };
        if (node === "profile_schema") {
          next.profile_schema = "done";
          next.propose_mapping = "running";
        } else if (node === "propose_mapping") {
          next.propose_mapping = "done";
          next.normalize_and_audit = "running";
        } else if (node === "normalize_and_audit") {
          next.normalize_and_audit = "done";
          next.hitl_gate = "running";
        } else if (node === "hitl_gate") {
          next.hitl_gate = "done";
          next.atomic_pg_commit = "running";
        } else if (node === "atomic_pg_commit") {
          next.atomic_pg_commit = "done";
        }
        return next;
      });
    },
    onInterruptRequired: () => {
      setNodeStatuses((prev) => ({
        ...prev,
        profile_schema: "done",
        propose_mapping: "done",
        normalize_and_audit: "done",
        hitl_gate: "paused",
        atomic_pg_commit: "idle",
      }));
    },
    onComplete: (res: AnalysisResponse) => {
      setAnalysis(res);
      setPolicies(res.policies);
      setDateLocale(res.date_locale);
      setTimings(res.node_timings_ms);
      if (res.paused_at_hitl) {
        setNodeStatuses({
          profile_schema: "done",
          propose_mapping: "done",
          normalize_and_audit: "done",
          hitl_gate: "paused",
          atomic_pg_commit: "idle",
        });
      } else {
        setNodeStatuses({
          profile_schema: "done",
          propose_mapping: "done",
          normalize_and_audit: "done",
          hitl_gate: "done",
          atomic_pg_commit: "done",
        });
        setCommittedState({
          batchId: res.batch_id,
          filename: res.filename,
          cleanRows: res.counts.clean_rows,
          quarantinedRows: res.counts.quarantined_rows,
          duplicatesSkipped: res.counts.duplicates_skipped,
        });
      }
    },
    onError: (msg: string) => {
      setErrorMsg(msg);
      setNodeStatuses(INITIAL_NODE_STATUSES);
    },
  });

  const runDemoDataset = async (ds: DemoDataset) => {
    setActiveDatasetId(ds.id);
    setSelectedSchemaId(ds.target_schema);
    resetRunState();
    setIsStreaming(true);
    try {
      await streamAnalyzeDataset(
        { datasetId: ds.id, targetSchema: ds.target_schema, dateLocale: "auto" },
        makeStreamCallbacks(),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to analyze dataset.");
      setNodeStatuses(INITIAL_NODE_STATUSES);
    } finally {
      setIsStreaming(false);
    }
  };

  const handleFileUpload = async (file: File) => {
    setActiveDatasetId(null);
    resetRunState();
    setIsStreaming(true);
    try {
      await streamUploadFile(
        { file, targetSchema: selectedSchemaId, dateLocale },
        makeStreamCallbacks(),
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Upload failed.");
      setNodeStatuses(INITIAL_NODE_STATUSES);
    } finally {
      setIsStreaming(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const refreshPreview = useCallback(
    async (
      batchId: string,
      nextOverrides: Record<string, string | null>,
      nextLocale: DateLocaleOption,
      nextPolicies: Record<string, AnomalyPolicyAction>,
    ) => {
      setIsPreviewing(true);
      setErrorMsg(null);
      try {
        const res = await previewBatch(batchId, {
          mapping_overrides: nextOverrides,
          date_locale: nextLocale,
          policies: nextPolicies,
        });
        setAnalysis((prev) =>
          prev
            ? {
                ...prev,
                mappings: res.mappings,
                anomalies: res.anomalies,
                policies: res.policies,
                counts: res.counts,
                rows: res.rows,
                date_locale: res.date_locale,
                date_locales: res.date_locales,
                duplicate_targets: res.duplicate_targets,
              }
            : prev,
        );
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Failed to recompute preview.");
      } finally {
        setIsPreviewing(false);
      }
    },
    [],
  );

  const handleOverrideChange = (sourceColumn: string, targetField: string | null) => {
    if (!analysis || committedState) return;
    const nextOverrides = { ...overrides, [sourceColumn]: targetField };
    setOverrides(nextOverrides);
    void refreshPreview(analysis.batch_id, nextOverrides, dateLocale, policies);
  };

  const handlePolicyChange = (code: string, action: AnomalyPolicyAction) => {
    if (!analysis || committedState) return;
    const nextPolicies = { ...policies, [code]: action };
    setPolicies(nextPolicies);
    void refreshPreview(analysis.batch_id, overrides, dateLocale, nextPolicies);
  };

  const handleLocaleChange = (nextLocale: DateLocaleOption) => {
    setDateLocale(nextLocale);
    if (!analysis || committedState) return;
    void refreshPreview(analysis.batch_id, overrides, nextLocale, policies);
  };

  const handleCommit = async () => {
    if (!analysis || isCommitting || committedState) return;
    setIsCommitting(true);
    setErrorMsg(null);
    setNodeStatuses((prev) => ({
      ...prev,
      hitl_gate: "done",
      atomic_pg_commit: "running",
    }));
    try {
      const res = await commitBatch(analysis.batch_id, {
        mapping_overrides: overrides,
        date_locale: dateLocale,
        policies,
        reviewer_note: reviewerNote.trim() || undefined,
      });
      setAnalysis((prev) =>
        prev
          ? {
              ...prev,
              status: "committed",
              paused_at_hitl: false,
              mappings: res.mappings,
              anomalies: res.anomalies,
              policies: res.policies,
              counts: res.counts,
              rows: res.rows,
              node_timings_ms: res.node_timings_ms,
            }
          : prev,
      );
      setTimings(res.node_timings_ms);
      setNodeStatuses({
        profile_schema: "done",
        propose_mapping: "done",
        normalize_and_audit: "done",
        hitl_gate: "done",
        atomic_pg_commit: "done",
      });
      setCommittedState({
        batchId: res.batch.batch_id,
        filename: res.batch.filename,
        cleanRows: res.counts.clean_rows,
        quarantinedRows: res.counts.quarantined_rows,
        duplicatesSkipped: res.counts.duplicates_skipped,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to commit batch.");
      setNodeStatuses((prev) => ({
        ...prev,
        hitl_gate: "paused",
        atomic_pg_commit: "idle",
      }));
    } finally {
      setIsCommitting(false);
    }
  };

  if (bootLoading) {
    return (
      <div className="space-y-4">
        <div className="h-10 w-72 animate-pulse rounded-md bg-[#E2E8F0]" />
        <div className="grid gap-4 md:grid-cols-3">
          <div className="h-28 animate-pulse rounded-lg bg-[#E2E8F0]" />
          <div className="h-28 animate-pulse rounded-lg bg-[#E2E8F0]" />
          <div className="h-28 animate-pulse rounded-lg bg-[#E2E8F0]" />
        </div>
        <div className="h-20 animate-pulse rounded-lg bg-[#E2E8F0]" />
      </div>
    );
  }

  if (bootError) {
    return (
      <div className="grid-surface rounded-lg border-[#FECDD3] bg-[#FFF1F2] p-6">
        <div className="flex items-start gap-3">
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#BE123C]" aria-hidden="true" />
          <div>
            <h1 className="text-base font-semibold text-[#0F172A]">Backend unavailable</h1>
            <p className="mt-1 text-sm text-[#BE123C]">{bootError}</p>
            <p className="mt-2 text-xs text-[#475569]">
              Start the FastAPI server (`uvicorn etlgraph.server:app --port 8000`) and reload this page.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-w-0 max-w-full space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="heading-page font-semibold text-[#0F172A]">
            Tabular Cleaning & Schema-Mapping Studio
          </h1>
          <p className="mt-1 max-w-[68ch] text-sm text-[#475569]">
            Upload messy CSV, TSV, or JSON exports (max 1 MB, 500 rows) or run a sample European dataset through the LangGraph human review gate.
          </p>
        </div>
        {health && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-[#475569]">
            <span className="font-mono-data inline-flex shrink-0 items-center whitespace-nowrap rounded-full border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1">
              Store: {health.storage_backend === "supabase_postgres" ? "PostgreSQL" : "SQLite WAL"}
            </span>
            <span className="font-mono-data inline-flex shrink-0 items-center whitespace-nowrap rounded-full border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1">
              {health.llm_tiebreak_enabled ? "LLM tie-break on" : "Deterministic mode"}
            </span>
          </div>
        )}
      </div>

      <section
        aria-label="Upload or choose sample dataset"
        className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]"
      >
        <div className="grid-surface min-w-0 max-w-full rounded-lg p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#0F172A]">Sample European Datasets</h2>
            <span className="text-xs text-[#475569]">Real messy exports</span>
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            {datasets.map((ds) => {
              const selected = activeDatasetId === ds.id;
              return (
                <button
                  key={ds.id}
                  type="button"
                  disabled={isStreaming}
                  onClick={() => void runDemoDataset(ds)}
                  className={`flex cursor-pointer flex-col items-start rounded-md border p-3 text-left transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60 ${
                    selected
                      ? "border-[#0D9488] bg-[#F0FDFA]"
                      : "border-[#E2E8F0] bg-[#F8FAFC] hover:border-[#0D9488] hover:bg-[#FFFFFF]"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <span className="font-mono-data rounded border border-[#E2E8F0] bg-[#FFFFFF] px-1.5 py-0.5 text-[10px] font-medium uppercase text-[#475569]">
                      {ds.source_format}
                    </span>
                    <Play className="h-3.5 w-3.5 shrink-0 text-[#0F766E]" aria-hidden="true" />
                  </div>
                  <span className="mt-2 text-xs font-semibold leading-snug text-[#0F172A]">
                    {ds.title}
                  </span>
                  <span className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-[#475569]">
                    {ds.description}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            const dropped = e.dataTransfer.files?.[0];
            if (dropped) void handleFileUpload(dropped);
          }}
          className={`grid-surface flex min-w-0 max-w-full flex-col justify-between rounded-lg p-4 transition-colors ${
            dragActive ? "border-[#0D9488] bg-[#F0FDFA]" : ""
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="target-schema-select" className="text-sm font-semibold text-[#0F172A]">
              Target Schema
            </label>
            <select
              id="target-schema-select"
              value={selectedSchemaId}
              disabled={isStreaming}
              onChange={(e) => setSelectedSchemaId(e.target.value)}
              className="min-h-[36px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F172A]"
            >
              {schemas.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>

          <div className="mt-3 flex flex-col items-center justify-center rounded-md border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-4 py-5 text-center">
            <FileSpreadsheet className="h-6 w-6 text-[#0F766E]" aria-hidden="true" />
            <p className="mt-2 text-xs text-[#475569]">
              Drop a <span className="font-mono-data font-medium text-[#0F172A]">.csv</span>,{" "}
              <span className="font-mono-data font-medium text-[#0F172A]">.tsv</span>, or{" "}
              <span className="font-mono-data font-medium text-[#0F172A]">.json</span> file here
            </p>
            <label htmlFor="tabular-file-upload" className="sr-only">
              Upload CSV, TSV, or JSON file
            </label>
            <input
              id="tabular-file-upload"
              ref={fileInputRef}
              type="file"
              accept=".csv,.tsv,.json,text/csv,text/tab-separated-values,application/json"
              className="sr-only"
              onChange={(e) => {
                const picked = e.target.files?.[0];
                if (picked) void handleFileUpload(picked);
              }}
            />
            <button
              type="button"
              disabled={isStreaming}
              onClick={() => fileInputRef.current?.click()}
              className="mt-3 inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md bg-[#0F766E] px-3.5 py-1.5 text-xs font-medium text-white transition-transform duration-100 hover:bg-[#115E59] active:scale-[0.98] disabled:opacity-60"
            >
              {isStreaming ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              Upload File
            </button>
          </div>
        </div>
      </section>

      <PipelineBar statuses={nodeStatuses} timings={timings} isStreaming={isStreaming} />

      {errorMsg && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-sm text-[#BE123C]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      {committedState && (
        <ExportMenu
          batchId={committedState.batchId}
          filename={committedState.filename}
          cleanRows={committedState.cleanRows}
          quarantinedRows={committedState.quarantinedRows}
          duplicatesSkipped={committedState.duplicatesSkipped}
        />
      )}

      {!analysis && !isStreaming && (
        <div className="grid-surface rounded-lg px-6 py-12 text-center">
          <h2 className="text-base font-semibold text-[#0F172A]">Select a dataset to start</h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-[#475569]">
            Pick one of the three messy European exports above or upload your own CSV, TSV, or JSON file to inspect column mapping confidence and row diffs.
          </p>
        </div>
      )}

      {analysis && activeSchema && (
        <div className="min-w-0 max-w-full space-y-5">
          <div className="grid-surface flex min-w-0 max-w-full flex-wrap items-center justify-between gap-4 rounded-lg px-4 py-3 sm:px-5">
            <div className="flex min-w-0 flex-wrap items-center gap-x-5 gap-y-2 text-xs">
              <div>
                <span className="text-[#475569]">File: </span>
                <span className="font-mono-data font-semibold text-[#0F172A]">
                  {analysis.filename}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Encoding: </span>
                <span className="font-mono-data font-medium text-[#0F172A]">
                  {analysis.encoding_used}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Rows: </span>
                <span className="font-mono-data font-semibold text-[#0F172A]">
                  {analysis.counts.total_rows}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Clean: </span>
                <span className="font-mono-data font-semibold text-[#047857]">
                  {analysis.counts.clean_rows}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Fixed: </span>
                <span className="font-mono-data font-semibold text-[#0F766E]">
                  {analysis.counts.fixed_rows}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Quarantine: </span>
                <span className="font-mono-data font-semibold text-[#BE123C]">
                  {analysis.counts.quarantined_rows}
                </span>
              </div>
              <div>
                <span className="text-[#475569]">Duplicates: </span>
                <span className="font-mono-data font-semibold text-[#B45309]">
                  {analysis.counts.duplicates_skipped}
                </span>
              </div>
            </div>
            {isPreviewing && (
              <span className="inline-flex items-center gap-1.5 text-xs text-[#0F766E]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                Updating diff...
              </span>
            )}
          </div>

          <ColumnMapper
            mappings={analysis.mappings}
            schema={activeSchema}
            threshold={analysis.confidence_threshold}
            disabled={Boolean(committedState) || isCommitting}
            onOverrideChange={handleOverrideChange}
          />

          {analysis.paused_at_hitl && !committedState && (
            <section
              aria-label="Human review gate policy controls"
              className="min-w-0 max-w-full rounded-lg border border-[#FDE68A] bg-[#FFFBEB] p-4 sm:p-5"
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex min-w-0 items-start gap-2.5">
                  <PauseCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#B45309]" aria-hidden="true" />
                  <div className="min-w-0">
                    <h2 className="text-base font-semibold text-[#0F172A]">
                      Human Mapping & Policy Gate
                    </h2>
                    <ul className="mt-1 space-y-0.5 break-words text-xs text-[#78350F]">
                      {analysis.gate_reasons.map((reason, idx) => (
                        <li key={idx}>{reason}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <label htmlFor="date-locale-select" className="text-xs font-medium text-[#0F172A]">
                    Slash Date Locale
                  </label>
                  <select
                    id="date-locale-select"
                    value={dateLocale}
                    onChange={(e) => handleLocaleChange(e.target.value as DateLocaleOption)}
                    className="min-h-[36px] rounded-md border border-[#FCD34D] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F172A]"
                  >
                    <option value="auto">Auto-detect</option>
                    <option value="DMY">EU (DD/MM/YYYY)</option>
                    <option value="MDY">US (MM/DD/YYYY)</option>
                  </select>
                </div>
              </div>

              {analysis.anomalies.length > 0 && (
                <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                  {analysis.anomalies.map((item) => (
                    <div
                      key={item.code}
                      className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-md border border-[#FDE68A] bg-[#FFFFFF] px-3 py-2"
                    >
                      <div className="min-w-0 flex-1 basis-[140px]">
                        <div className="font-mono-data truncate text-[11px] font-semibold text-[#0F172A]">
                          {item.code}
                        </div>
                        <div className="truncate text-[11px] text-[#475569]">
                          {item.label} ({item.count})
                        </div>
                      </div>
                      <select
                        aria-label={`Policy for ${item.code}`}
                        value={policies[item.code] || item.policy}
                        onChange={(e) =>
                          handlePolicyChange(item.code, e.target.value as AnomalyPolicyAction)
                        }
                        className="min-h-[34px] shrink-0 rounded border border-[#CBD5E1] bg-[#FFFFFF] px-2 py-1 text-xs text-[#0F172A]"
                      >
                        {POLICY_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              )}

              <div className="mt-4 flex flex-col gap-3 border-t border-[#FDE68A] pt-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="w-full flex-1 sm:max-w-md">
                  <input
                    type="text"
                    value={reviewerNote}
                    onChange={(e) => setReviewerNote(e.target.value)}
                    maxLength={300}
                    placeholder="Optional reviewer note stored with batch commit..."
                    aria-label="Optional reviewer note"
                    className="min-h-[40px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-2 text-xs text-[#0F172A] placeholder:text-[#64748B]"
                  />
                  {analysis.duplicate_targets.length > 0 && (
                    <p className="mt-1.5 text-xs font-medium text-[#BE123C]">
                      Resolve duplicate target mappings ({analysis.duplicate_targets.join(", ")}) before committing.
                    </p>
                  )}
                </div>
                <button
                  type="button"
                  disabled={
                    isCommitting ||
                    isPreviewing ||
                    analysis.duplicate_targets.length > 0
                  }
                  onClick={() => void handleCommit()}
                  className="inline-flex min-h-[42px] w-full shrink-0 cursor-pointer items-center justify-center gap-2 whitespace-nowrap rounded-md bg-[#0F766E] px-5 py-2 text-sm font-semibold text-white transition-transform duration-100 hover:bg-[#115E59] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto"
                >
                  {isCommitting ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Check className="h-4 w-4" aria-hidden="true" />
                  )}
                  Approve & Commit Clean Batch
                </button>
              </div>
            </section>
          )}

          <RowDiffGrid rows={analysis.rows} schema={activeSchema} />
        </div>
      )}
    </div>
  );
}

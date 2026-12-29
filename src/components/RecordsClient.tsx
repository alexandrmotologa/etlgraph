"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  Database,
  FileCode2,
  FileJson2,
  FileSpreadsheet,
  Search,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { downloadExport, fetchBatches, fetchRecords } from "@/lib/api";
import type { BatchSummary, CleanRecord } from "@/lib/types";

export function RecordsClient() {
  const searchParams = useSearchParams();
  const [batchId, setBatchId] = useState(searchParams.get("batch_id") || "");
  const [targetSchema, setTargetSchema] = useState("");
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [rows, setRows] = useState<CleanRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const limit = 25;

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [recRes, bRes] = await Promise.all([
        fetchRecords({
          batchId: batchId || undefined,
          targetSchema: targetSchema || undefined,
          q: appliedQuery || undefined,
          limit,
          offset,
        }),
        fetchBatches(50, 0),
      ]);
      setRows(recRes.items);
      setTotal(recRes.total);
      setBatches(bRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load clean records.");
    } finally {
      setLoading(false);
    }
  }, [batchId, targetSchema, appliedQuery, offset]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async (fmt: "csv" | "sql" | "jsonl") => {
    if (!batchId) return;
    try {
      await downloadExport(batchId, fmt, `${batchId}_${fmt}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed.");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="heading-page font-semibold text-[#0F172A]">
            Committed Clean Ledger
          </h1>
          <p className="mt-1 max-w-[65ch] text-sm text-[#475569]">
            Browse normalized records stored in Postgres or SQLite WAL, inspect generated <code className="font-mono-data text-xs">rag_text</code> snippets for <code className="font-mono-data text-xs">pgvector</code>, and download batch exports.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {batchId && (
            <>
              <button
                type="button"
                onClick={() => void handleExport("csv")}
                className="inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md bg-[#0F766E] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#115E59]"
              >
                <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
                CSV
              </button>
              <button
                type="button"
                onClick={() => void handleExport("sql")}
                className="inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <FileCode2 className="h-3.5 w-3.5 text-[#0F766E]" aria-hidden="true" />
                SQL
              </button>
              <button
                type="button"
                onClick={() => void handleExport("jsonl")}
                className="inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <FileJson2 className="h-3.5 w-3.5 text-[#0F766E]" aria-hidden="true" />
                JSONL
              </button>
            </>
          )}
          <Link
            href="/"
            className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Pipeline Studio
          </Link>
        </div>
      </div>

      <section className="grid-surface flex flex-wrap items-end gap-3 rounded-lg p-4">
        <div className="flex min-w-[200px] flex-1 flex-col gap-1">
          <label htmlFor="r-batch-filter" className="text-xs font-medium text-[#475569]">
            Batch
          </label>
          <select
            id="r-batch-filter"
            value={batchId}
            onChange={(e) => {
              setBatchId(e.target.value);
              setOffset(0);
            }}
            className="min-h-[38px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 py-1.5 text-xs text-[#0F172A]"
          >
            <option value="">All batches</option>
            {batches.map((b) => (
              <option key={b.batch_id} value={b.batch_id}>
                {b.filename} · {b.batch_id.slice(0, 12)} ({b.clean_rows} clean)
              </option>
            ))}
          </select>
        </div>

        <div className="flex min-w-[170px] flex-col gap-1">
          <label htmlFor="r-schema-filter" className="text-xs font-medium text-[#475569]">
            Target Schema
          </label>
          <select
            id="r-schema-filter"
            value={targetSchema}
            onChange={(e) => {
              setTargetSchema(e.target.value);
              setOffset(0);
            }}
            className="min-h-[38px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 py-1.5 text-xs text-[#0F172A]"
          >
            <option value="">All schemas</option>
            <option value="invoices">invoices</option>
            <option value="crm_contacts">crm_contacts</option>
            <option value="ecommerce_orders">ecommerce_orders</option>
          </select>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            setAppliedQuery(query.trim());
            setOffset(0);
          }}
          className="flex min-w-[220px] flex-1 items-end gap-2"
        >
          <div className="flex flex-1 flex-col gap-1">
            <label htmlFor="r-search" className="text-xs font-medium text-[#475569]">
              Search key or RAG text
            </label>
            <input
              id="r-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. mueller, INV-2026, EUR"
              className="min-h-[38px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-1.5 text-xs text-[#0F172A] placeholder:text-[#64748B]"
            />
          </div>
          <button
            type="submit"
            className="inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md bg-[#0F172A] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#1E293B]"
          >
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
            Search
          </button>
        </form>
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-[#FECDD3] bg-[#FFF1F2] px-4 py-3 text-sm text-[#BE123C]"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      <section className="grid-surface min-w-0 max-w-full rounded-lg">
        {loading ? (
          <div className="space-y-3 p-5">
            <div className="h-10 animate-pulse rounded bg-[#E2E8F0]" />
            <div className="h-10 animate-pulse rounded bg-[#E2E8F0]" />
            <div className="h-10 animate-pulse rounded bg-[#E2E8F0]" />
          </div>
        ) : rows.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <Database className="mx-auto h-7 w-7 text-[#94A3B8]" aria-hidden="true" />
            <h2 className="mt-3 text-sm font-semibold text-[#0F172A]">No committed records yet</h2>
            <p className="mt-1 text-xs text-[#475569]">
              Approve and commit a batch in Pipeline Studio to populate the clean ledger and export RAG-ready JSONL.
            </p>
          </div>
        ) : (
          <div className="table-scroll">
            <table className="w-full min-w-[820px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#475569]">
                  <th className="px-4 py-2.5">Record Key</th>
                  <th className="px-3 py-2.5">Schema</th>
                  <th className="px-3 py-2.5">RAG Text (pgvector-ready)</th>
                  <th className="w-28 px-4 py-2.5 text-right">JSON</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {rows.map((rec) => {
                  const open = expandedId === rec.id;
                  return (
                    <tr key={rec.id} className="align-top hover:bg-[#F8FAFC]">
                      <td className="font-mono-data whitespace-nowrap px-4 py-3 font-medium text-[#0F172A]">
                        {rec.record_key}
                      </td>
                      <td className="px-3 py-3">
                        <span className="font-mono-data inline-flex whitespace-nowrap rounded-full border border-[#99F6E4] bg-[#F0FDFA] px-2 py-0.5 text-[11px] text-[#0F766E]">
                          {rec.target_schema}
                        </span>
                      </td>
                      <td className="max-w-[460px] px-3 py-3 text-[#334155]">
                        <p className="leading-relaxed">{rec.rag_text}</p>
                        {open && (
                          <pre className="font-mono-data mt-2 whitespace-pre-wrap break-all rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-[11px] text-[#0F172A]">
                            {JSON.stringify(rec.normalized_json, null, 2)}
                          </pre>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        <button
                          type="button"
                          aria-expanded={open}
                          onClick={() => setExpandedId(open ? null : rec.id)}
                          className="inline-flex min-h-[34px] shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                        >
                          {open ? (
                            <>
                              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Hide</span>
                              <span className="sr-only"> JSON for {rec.record_key}</span>
                            </>
                          ) : (
                            <>
                              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Inspect</span>
                              <span className="sr-only"> JSON for {rec.record_key}</span>
                            </>
                          )}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {total > limit && (
          <div className="flex items-center justify-between gap-2 border-t border-[#E2E8F0] px-4 py-2.5 text-xs text-[#475569]">
            <span className="font-mono-data">
              Showing {offset + 1} to {Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((v) => Math.max(0, v - limit))}
                className="min-h-[34px] cursor-pointer rounded-md border border-[#E2E8F0] px-3 py-1 font-medium text-[#0F172A] disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset((v) => v + limit)}
                className="min-h-[34px] cursor-pointer rounded-md border border-[#E2E8F0] px-3 py-1 font-medium text-[#0F172A] disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

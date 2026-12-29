"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, ArrowLeft, Download, ShieldAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { downloadExport, fetchBatches, fetchQuarantine } from "@/lib/api";
import type { BatchSummary, QuarantineRecord } from "@/lib/types";

const ISSUE_FILTERS = [
  "",
  "INVALID_IBAN_MOD97",
  "INVALID_DATE",
  "MIXED_DATE_LOCALE",
  "AMBIGUOUS_DATE_LOCALE",
  "INVALID_MONEY",
  "MALFORMED_EMAIL",
  "MISSING_REQUIRED",
];

export function QuarantineClient() {
  const searchParams = useSearchParams();
  const [batchId, setBatchId] = useState(searchParams.get("batch_id") || "");
  const [issueCode, setIssueCode] = useState("");
  const [batches, setBatches] = useState<BatchSummary[]>([]);
  const [rows, setRows] = useState<QuarantineRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const limit = 25;

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [qRes, bRes] = await Promise.all([
        fetchQuarantine({
          batchId: batchId || undefined,
          issueCode: issueCode || undefined,
          limit,
          offset,
        }),
        fetchBatches(50, 0),
      ]);
      setRows(qRes.items);
      setTotal(qRes.total);
      setBatches(bRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load quarantine rows.");
    } finally {
      setLoading(false);
    }
  }, [batchId, issueCode, offset]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async () => {
    if (!batchId) return;
    try {
      await downloadExport(batchId, "quarantine_csv", `${batchId}_quarantine.csv`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download error report.");
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="heading-page font-semibold text-[#0F172A]">
            Quarantined Rows & Diagnostics
          </h1>
          <p className="mt-1 max-w-[65ch] text-sm text-[#475569]">
            Inspect rejected rows preserved with their raw source values, attempted normalization, and exact validation codes.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {batchId && (
            <button
              type="button"
              onClick={() => void handleExport()}
              className="inline-flex min-h-[38px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md border border-[#FECDD3] bg-[#FFF1F2] px-3 py-1.5 text-xs font-medium text-[#BE123C] hover:bg-[#FFE4E6]"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export Error Report CSV
            </button>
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
          <label htmlFor="q-batch-filter" className="text-xs font-medium text-[#475569]">
            Filter by Batch
          </label>
          <select
            id="q-batch-filter"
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
                {b.filename} · {b.batch_id.slice(0, 12)} ({b.quarantined_rows} quarantined)
              </option>
            ))}
          </select>
        </div>

        <div className="flex min-w-[200px] flex-1 flex-col gap-1">
          <label htmlFor="q-issue-filter" className="text-xs font-medium text-[#475569]">
            Filter by Violation Code
          </label>
          <select
            id="q-issue-filter"
            value={issueCode}
            onChange={(e) => {
              setIssueCode(e.target.value);
              setOffset(0);
            }}
            className="font-mono-data min-h-[38px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 py-1.5 text-xs text-[#0F172A]"
          >
            {ISSUE_FILTERS.map((code) => (
              <option key={code || "all"} value={code}>
                {code || "All violation codes"}
              </option>
            ))}
          </select>
        </div>

        <div className="font-mono-data pb-2 text-xs text-[#475569]">
          Total quarantined: <strong className="text-[#BE123C]">{total}</strong>
        </div>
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
            <ShieldAlert className="mx-auto h-7 w-7 text-[#94A3B8]" aria-hidden="true" />
            <h2 className="mt-3 text-sm font-semibold text-[#0F172A]">No quarantined rows</h2>
            <p className="mt-1 text-xs text-[#475569]">
              Commit a messy batch from Pipeline Studio to inspect rejected rows and export client error reports.
            </p>
          </div>
        ) : (
          <div className="table-scroll">
            <table className="w-full min-w-[820px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#475569]">
                  <th className="w-24 px-4 py-2.5">Row</th>
                  <th className="w-60 px-3 py-2.5">Violations</th>
                  <th className="px-3 py-2.5">Raw Source Payload</th>
                  <th className="px-4 py-2.5">Attempted Parse</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {rows.map((row) => (
                  <tr key={row.id} className="align-top hover:bg-[#FFF1F2]/30">
                    <td className="font-mono-data px-4 py-3 text-[#475569]">
                      <div>#{row.row_index + 1}</div>
                      <div className="mt-0.5 text-[10px] text-[#64748B]">{row.batch_id.slice(0, 12)}</div>
                    </td>
                    <td className="px-3 py-3">
                      <div className="space-y-1.5">
                        {row.issues.map((iss, idx) => (
                          <div key={`${row.id}-${idx}`}>
                            <span className="font-mono-data inline-flex items-center whitespace-nowrap rounded-full border border-[#FECDD3] bg-[#FFF1F2] px-2 py-0.5 text-[11px] font-medium text-[#BE123C]">
                              {iss.code}
                            </span>
                            <p className="mt-0.5 text-[11px] text-[#475569]">
                              <span className="font-medium text-[#0F172A]">{iss.field}:</span> {iss.message}
                            </p>
                          </div>
                        ))}
                      </div>
                    </td>
                    <td className="font-mono-data max-w-[300px] px-3 py-3 text-[11px] text-[#334155]">
                      <pre className="whitespace-pre-wrap break-all">
                        {JSON.stringify(row.raw_json, null, 2)}
                      </pre>
                    </td>
                    <td className="font-mono-data max-w-[300px] px-4 py-3 text-[11px] text-[#0F766E]">
                      <pre className="whitespace-pre-wrap break-all">
                        {JSON.stringify(row.attempted_json, null, 2)}
                      </pre>
                    </td>
                  </tr>
                ))}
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

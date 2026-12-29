"use client";

import Link from "next/link";
import { CheckCircle2, Database, Download, FileCode2, FileJson2, FileSpreadsheet, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { downloadExport } from "@/lib/api";

interface ExportMenuProps {
  batchId: string;
  filename: string;
  cleanRows: number;
  quarantinedRows: number;
  duplicatesSkipped: number;
}

export function ExportMenu({
  batchId,
  filename,
  cleanRows,
  quarantinedRows,
  duplicatesSkipped,
}: ExportMenuProps) {
  const [busyFmt, setBusyFmt] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const handleDownload = async (fmt: "csv" | "sql" | "jsonl" | "quarantine_csv", suffix: string) => {
    setBusyFmt(fmt);
    setErr(null);
    try {
      const stem = filename.replace(/\.[^.]+$/, "") || "etlgraph";
      await downloadExport(batchId, fmt, `${stem}_${suffix}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Export failed.");
    } finally {
      setBusyFmt(null);
    }
  };

  return (
    <section
      aria-label="Commit summary and exports"
      className="min-w-0 max-w-full rounded-lg border border-[#A7F3D0] bg-[#ECFDF5] p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-[#047857]" aria-hidden="true" />
          <div>
            <h2 className="text-base font-semibold text-[#0F172A]">Batch Committed</h2>
            <p className="font-mono-data mt-1 text-xs text-[#047857]">
              {cleanRows} clean upserted · {quarantinedRows} quarantined · {duplicatesSkipped} duplicates skipped
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={`/records?batch_id=${encodeURIComponent(batchId)}`}
            className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-[#A7F3D0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#F0FDFA]"
          >
            <Database className="h-3.5 w-3.5 text-[#0F766E]" aria-hidden="true" />
            View Clean Ledger
          </Link>
          <Link
            href={`/quarantine?batch_id=${encodeURIComponent(batchId)}`}
            className="inline-flex min-h-[38px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border border-[#A7F3D0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-[#FFF1F2]"
          >
            <ShieldAlert className="h-3.5 w-3.5 text-[#BE123C]" aria-hidden="true" />
            Inspect Quarantine
          </Link>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busyFmt !== null}
          onClick={() => handleDownload("csv", "clean.csv")}
          className="inline-flex min-h-[40px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md bg-[#0F766E] px-3.5 py-2 text-xs font-medium text-white transition-transform duration-100 hover:bg-[#115E59] active:scale-[0.98] disabled:opacity-60"
        >
          <FileSpreadsheet className="h-4 w-4 shrink-0" aria-hidden="true" />
          Clean CSV (safe)
        </button>
        <button
          type="button"
          disabled={busyFmt !== null}
          onClick={() => handleDownload("sql", "upsert.sql")}
          className="inline-flex min-h-[40px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#0F172A] transition-transform duration-100 hover:bg-[#F8FAFC] active:scale-[0.98] disabled:opacity-60"
        >
          <FileCode2 className="h-4 w-4 shrink-0 text-[#0F766E]" aria-hidden="true" />
          Postgres ON CONFLICT SQL
        </button>
        <button
          type="button"
          disabled={busyFmt !== null}
          onClick={() => handleDownload("jsonl", "rag.jsonl")}
          className="inline-flex min-h-[40px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#0F172A] transition-transform duration-100 hover:bg-[#F8FAFC] active:scale-[0.98] disabled:opacity-60"
        >
          <FileJson2 className="h-4 w-4 shrink-0 text-[#0F766E]" aria-hidden="true" />
          RAG JSONL (pgvector)
        </button>
        {quarantinedRows > 0 && (
          <button
            type="button"
            disabled={busyFmt !== null}
            onClick={() => handleDownload("quarantine_csv", "quarantine.csv")}
            className="inline-flex min-h-[40px] shrink-0 cursor-pointer items-center gap-2 whitespace-nowrap rounded-md border border-[#FECDD3] bg-[#FFFFFF] px-3.5 py-2 text-xs font-medium text-[#BE123C] transition-transform duration-100 hover:bg-[#FFF1F2] active:scale-[0.98] disabled:opacity-60"
          >
            <Download className="h-4 w-4 shrink-0" aria-hidden="true" />
            Error Report CSV
          </button>
        )}
      </div>

      {err && <p className="mt-2 text-xs font-medium text-[#BE123C]">{err}</p>}
    </section>
  );
}

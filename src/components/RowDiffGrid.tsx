"use client";

import { ArrowRight, CheckCircle2, Copy, ShieldAlert, Wrench } from "lucide-react";
import { useMemo, useState } from "react";
import type { AuditedRow, TargetSchemaSpec } from "@/lib/types";

type RowFilter = "all" | "fixed" | "quarantine" | "skip_duplicate" | "clean";

interface RowDiffGridProps {
  rows: AuditedRow[];
  schema: TargetSchemaSpec;
}

const FILTER_TABS: { id: RowFilter; label: string }[] = [
  { id: "all", label: "All Rows" },
  { id: "fixed", label: "Auto-Fixed" },
  { id: "quarantine", label: "Quarantine" },
  { id: "skip_duplicate", label: "Duplicates" },
  { id: "clean", label: "Clean" },
];

export function RowDiffGrid({ rows, schema }: RowDiffGridProps) {
  const [filter, setFilter] = useState<RowFilter>("all");
  const [page, setPage] = useState(0);
  const pageSize = 15;

  const counts = useMemo(() => {
    const c = { all: rows.length, fixed: 0, quarantine: 0, skip_duplicate: 0, clean: 0 };
    for (const r of rows) {
      c[r.action] += 1;
    }
    return c;
  }, [rows]);

  const filtered = useMemo(() => {
    if (filter === "all") return rows;
    return rows.filter((r) => r.action === filter);
  }, [rows, filter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, totalPages - 1);
  const slice = filtered.slice(safePage * pageSize, (safePage + 1) * pageSize);

  return (
    <section className="grid-surface min-w-0 max-w-full rounded-lg" aria-label="Before and after row diff preview">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-4 py-3 sm:px-5">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-[#0F172A]">
            Before / After Row Diff Preview
          </h2>
          <p className="mt-0.5 text-xs text-[#475569]">
            Raw spreadsheet values are rendered as plain text with exact normalization diffs inline.
          </p>
        </div>

        <div className="table-scroll min-w-0 max-w-full">
          <div className="flex w-max items-center gap-1" role="tablist" aria-label="Filter rows by outcome">
            {FILTER_TABS.map((tab) => {
              const active = filter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => {
                    setFilter(tab.id);
                    setPage(0);
                  }}
                  className={`inline-flex min-h-[36px] shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? "bg-[#0F172A] text-white"
                      : "border border-[#E2E8F0] bg-[#FFFFFF] text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                  }`}
                >
                  <span>{tab.label}</span>
                  <span
                    className={`font-mono-data rounded px-1.5 py-0.5 text-[11px] ${
                      active ? "bg-white/20 text-white" : "bg-[#F1F5F9] text-[#475569]"
                    }`}
                  >
                    {counts[tab.id]}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {slice.length === 0 ? (
        <div className="px-6 py-10 text-center text-sm text-[#475569]">
          No rows match the selected filter.
        </div>
      ) : (
        <div className="table-scroll">
          <table className="w-full min-w-[920px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#475569]">
                <th className="sticky left-0 z-10 w-14 border-r border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-right">
                  #
                </th>
                <th className="w-32 px-3 py-2.5">Outcome</th>
                {schema.fields.map((f) => (
                  <th key={f.name} className="min-w-[140px] px-3 py-2.5">
                    {f.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {slice.map((row) => {
                const cellByField = new Map(row.cells.map((c) => [c.field, c]));
                const badge =
                  row.action === "quarantine"
                    ? {
                        cls: "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]",
                        label: "Quarantine",
                        Icon: ShieldAlert,
                      }
                    : row.action === "skip_duplicate"
                      ? {
                          cls: "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]",
                          label: "Duplicate",
                          Icon: Copy,
                        }
                      : row.action === "fixed"
                        ? {
                            cls: "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]",
                            label: "Auto-Fixed",
                            Icon: Wrench,
                          }
                        : {
                            cls: "border-[#E2E8F0] bg-[#F8FAFC] text-[#334155]",
                            label: "Clean",
                            Icon: CheckCircle2,
                          };

                const rowTint =
                  row.action === "quarantine"
                    ? "bg-[#FFF1F2]/35"
                    : row.action === "skip_duplicate"
                      ? "bg-[#FFFBEB]/40"
                      : "bg-[#FFFFFF]";

                return (
                  <tr key={row.row_index} className={`align-top ${rowTint}`}>
                    <td className="font-mono-data sticky left-0 z-10 border-r border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5 text-right text-[#475569]">
                      {row.row_index + 1}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}
                      >
                        <badge.Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
                        {badge.label}
                      </span>
                      {row.issues.length > 0 && (
                        <div className="mt-1 space-y-0.5">
                          {row.issues.slice(0, 2).map((iss, idx) => (
                            <div
                              key={`${row.row_index}-${idx}`}
                              title={iss.message}
                              className="font-mono-data text-[10px] text-[#475569]"
                            >
                              {iss.code}
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                    {schema.fields.map((field) => {
                      const cell = cellByField.get(field.name);
                      if (!cell) {
                        return (
                          <td key={field.name} className="px-3 py-2.5 text-[#94A3B8]">
                            -
                          </td>
                        );
                      }
                      const cellClass =
                        cell.status === "error"
                          ? "bg-[#FFF1F2] text-[#BE123C]"
                          : cell.status === "warning"
                            ? "bg-[#FFFBEB] text-[#B45309]"
                            : cell.status === "fixed"
                              ? "bg-[#ECFDF5] text-[#047857]"
                              : "text-[#0F172A]";
                      const changed = cell.raw.trim() !== cell.clean.trim() && cell.status !== "unchanged";

                      return (
                        <td
                          key={field.name}
                          title={cell.message || undefined}
                          className={`font-mono-data whitespace-nowrap px-3 py-2.5 ${cellClass}`}
                        >
                          {changed ? (
                            <div className="flex flex-col gap-0.5">
                              <span className="max-w-[260px] truncate text-[11px] line-through opacity-75">
                                {cell.raw || "(empty)"}
                              </span>
                              <span className="flex items-center gap-1 font-medium">
                                <ArrowRight className="h-3 w-3 shrink-0" aria-hidden="true" />
                                <span className="max-w-[260px] truncate">{cell.clean || "(empty)"}</span>
                              </span>
                            </div>
                          ) : (
                            <span className="inline-block max-w-[260px] truncate align-bottom">
                              {cell.clean || cell.raw || "(empty)"}
                            </span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-between gap-2 border-t border-[#E2E8F0] px-4 py-2.5 text-xs text-[#475569] sm:px-5">
          <span className="font-mono-data">
            Showing {safePage * pageSize + 1} to {Math.min((safePage + 1) * pageSize, filtered.length)} of {filtered.length}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={safePage === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="min-h-[34px] cursor-pointer whitespace-nowrap rounded-md border border-[#E2E8F0] px-3 py-1 font-medium text-[#0F172A] hover:bg-[#F1F5F9] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              className="min-h-[34px] cursor-pointer whitespace-nowrap rounded-md border border-[#E2E8F0] px-3 py-1 font-medium text-[#0F172A] hover:bg-[#F1F5F9] disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

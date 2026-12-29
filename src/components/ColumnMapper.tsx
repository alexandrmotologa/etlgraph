"use client";

import { AlertTriangle, ArrowRight, CheckCircle2, Info } from "lucide-react";
import { useState } from "react";
import type { MappingEntry, TargetSchemaSpec } from "@/lib/types";

interface ColumnMapperProps {
  mappings: MappingEntry[];
  schema: TargetSchemaSpec;
  threshold: number;
  disabled?: boolean;
  onOverrideChange: (sourceColumn: string, targetField: string | null) => void;
}

export function ColumnMapper({
  mappings,
  schema,
  threshold,
  disabled = false,
  onOverrideChange,
}: ColumnMapperProps) {
  const [expandedCol, setExpandedCol] = useState<string | null>(null);
  const thresholdPct = Math.round(threshold * 100);

  return (
    <section className="grid-surface min-w-0 max-w-full rounded-lg" aria-label="Column schema mapping matrix">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-4 py-3 sm:px-5">
        <div>
          <h2 className="text-base font-semibold text-[#0F172A]">
            Column Mapping Matrix
          </h2>
          <p className="mt-0.5 text-xs text-[#475569]">
            Target schema: <span className="font-medium text-[#0F172A]">{schema.name}</span>. Adjust any dropdown to override mappings before commit.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-mono-data inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[#A7F3D0] bg-[#ECFDF5] px-2.5 py-1 font-medium text-[#047857]">
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
            {`>= ${thresholdPct}%`}
          </span>
          <span className="font-mono-data inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-1 font-medium text-[#B45309]">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            {`< ${thresholdPct}% Review`}
          </span>
        </div>
      </div>

      <div className="table-scroll">
        <table className="w-full min-w-[780px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-xs font-medium text-[#475569]">
              <th className="px-4 py-2.5 sm:px-5">Source Column</th>
              <th className="px-3 py-2.5">Samples</th>
              <th className="w-10 px-2 py-2.5 text-center" aria-label="Maps to" />
              <th className="px-3 py-2.5">Target Field</th>
              <th className="px-3 py-2.5">Confidence</th>
              <th className="px-4 py-2.5 text-right sm:px-5">Signals</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {mappings.map((m) => {
              const isLow = m.needs_review || m.duplicate_target;
              const isExpanded = expandedCol === m.source_column;
              const badgeTone = m.duplicate_target
                ? "border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]"
                : m.method === "human_override"
                  ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                  : isLow
                    ? "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                    : "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]";

              return (
                <tr key={m.source_column} className="align-top transition-colors hover:bg-[#F8FAFC]">
                  <td className="px-4 py-3 sm:px-5">
                    <div className="font-medium text-[#0F172A]">{m.source_column}</div>
                    <div className="font-mono-data mt-0.5 text-[11px] text-[#475569]">
                      {m.inferred_type} · {m.unique_pct}% unique · {m.null_pct}% null
                    </div>
                  </td>
                  <td className="max-w-[230px] px-3 py-3">
                    <div className="flex flex-wrap gap-1">
                      {m.sample_values.length === 0 ? (
                        <span className="text-xs italic text-[#64748B]">All empty</span>
                      ) : (
                        m.sample_values.slice(0, 2).map((sv, idx) => (
                          <span
                            key={`${m.source_column}-${idx}`}
                            title={sv}
                            className="font-mono-data inline-block max-w-[200px] truncate rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 text-[11px] text-[#334155]"
                          >
                            {sv}
                          </span>
                        ))
                      )}
                    </div>
                  </td>
                  <td className="px-2 py-3.5 text-center">
                    <ArrowRight
                      className={`mx-auto h-4 w-4 ${
                        m.duplicate_target
                          ? "text-[#BE123C]"
                          : isLow
                            ? "text-[#B45309]"
                            : "text-[#0D9488]"
                      }`}
                      aria-hidden="true"
                    />
                  </td>
                  <td className="px-3 py-2.5">
                    <label htmlFor={`map-${m.source_column}`} className="sr-only">
                      Target field for {m.source_column}
                    </label>
                    <select
                      id={`map-${m.source_column}`}
                      disabled={disabled}
                      value={m.target_field ?? "__ignore__"}
                      onChange={(e) => {
                        const val = e.target.value;
                        onOverrideChange(m.source_column, val === "__ignore__" ? null : val);
                      }}
                      className={`min-h-[38px] w-full min-w-[200px] max-w-[260px] rounded-md border bg-[#FFFFFF] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] transition-colors disabled:cursor-not-allowed disabled:bg-[#F1F5F9] ${
                        m.duplicate_target
                          ? "border-[#E11D48]"
                          : isLow
                            ? "border-[#D97706]"
                            : "border-[#CBD5E1] hover:border-[#0D9488]"
                      }`}
                    >
                      <option value="__ignore__">Ignore column</option>
                      {schema.fields.map((field) => (
                        <option key={field.name} value={field.name}>
                          {field.label}{field.required ? " *" : ""}
                        </option>
                      ))}
                    </select>
                    {m.duplicate_target && (
                      <p className="mt-1 text-xs font-medium text-[#BE123C]">
                        Duplicate target assignment
                      </p>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    <span
                      className={`font-mono-data inline-flex shrink-0 items-center whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeTone}`}
                    >
                      {m.method === "human_override" ? "Override" : `${m.confidence_pct}%`}
                    </span>
                    {m.method === "llm_tiebreak" && (
                      <div className="mt-1 text-[11px] text-[#0F766E]">LLM tie-break</div>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right sm:px-5">
                    <button
                      type="button"
                      onClick={() => setExpandedCol(isExpanded ? null : m.source_column)}
                      aria-expanded={isExpanded}
                      className="inline-flex min-h-[34px] shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#475569] transition-colors hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                    >
                      <Info className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>{isExpanded ? "Hide" : "Inspect"}</span>
                      <span className="sr-only"> signals for {m.source_column}</span>
                    </button>
                    {isExpanded && (
                      <div className="mt-2 ml-auto w-56 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-left text-xs text-[#334155]">
                        <div className="flex justify-between gap-2">
                          <span>Header (45%)</span>
                          <span className="font-mono-data font-medium">
                            {Math.round(m.signals.header_similarity * 100)}%
                          </span>
                        </div>
                        <div className="mt-1 flex justify-between gap-2">
                          <span>Values (40%)</span>
                          <span className="font-mono-data font-medium">
                            {Math.round(m.signals.value_pattern * 100)}%
                          </span>
                        </div>
                        <div className="mt-1 flex justify-between gap-2">
                          <span>Fit (15%)</span>
                          <span className="font-mono-data font-medium">
                            {Math.round(m.signals.uniqueness_fit * 100)}%
                          </span>
                        </div>
                        {m.reason && (
                          <p className="mt-2 border-t border-[#E2E8F0] pt-1.5 text-[11px] text-[#475569]">
                            {m.reason}
                          </p>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

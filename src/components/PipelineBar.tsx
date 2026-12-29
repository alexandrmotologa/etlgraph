"use client";

import { CheckCircle2, ChevronRight, Circle, Loader2, PauseCircle } from "lucide-react";

export type PipelineNodeId =
  | "profile_schema"
  | "propose_mapping"
  | "normalize_and_audit"
  | "hitl_gate"
  | "atomic_pg_commit";

export type PipelineNodeStatus = "idle" | "running" | "done" | "paused";

interface PipelineNodeDef {
  id: PipelineNodeId;
  label: string;
  detail: string;
}

const NODES: PipelineNodeDef[] = [
  { id: "profile_schema", label: "Profile", detail: "Types & encoding" },
  { id: "propose_mapping", label: "Map Schema", detail: "EN/DE/RO/RU score" },
  { id: "normalize_and_audit", label: "Audit Rows", detail: "Mod-97, cents, dates" },
  { id: "hitl_gate", label: "Human Gate", detail: "interrupt() diff" },
  { id: "atomic_pg_commit", label: "Commit", detail: "Atomic upsert" },
];

export interface PipelineBarProps {
  statuses: Record<PipelineNodeId, PipelineNodeStatus>;
  timings: Record<string, number>;
  isStreaming: boolean;
}

export function PipelineBar({ statuses, timings, isStreaming }: PipelineBarProps) {
  return (
    <section
      aria-label="LangGraph execution pipeline"
      className="grid-surface rounded-lg p-3 sm:p-4"
    >
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold text-[#0F172A]">LangGraph Pipeline</span>
        <span className="font-mono-data text-xs text-[#475569]">
          {isStreaming
            ? "Streaming SSE updates..."
            : statuses.atomic_pg_commit === "done"
              ? "Committed"
              : statuses.hitl_gate === "paused"
                ? "Paused at interrupt() gate"
                : "Ready"}
        </span>
      </div>

      <div className="table-scroll">
        <ol className="flex min-w-max items-stretch gap-2 pb-1">
          {NODES.map((node, index) => {
            const st = statuses[node.id] || "idle";
            const ms = timings[node.id];

            const tone =
              st === "done"
                ? "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
                : st === "paused"
                  ? "border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]"
                  : st === "running"
                    ? "border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]"
                    : "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]";

            return (
              <li key={node.id} className="flex items-center gap-2">
                <div
                  className={`flex min-w-[148px] items-center gap-2.5 rounded-md border px-3 py-2 transition-colors duration-200 ${tone}`}
                >
                  {st === "done" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                  ) : st === "paused" ? (
                    <PauseCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  ) : st === "running" ? (
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                  ) : (
                    <Circle className="h-4 w-4 shrink-0 opacity-60" aria-hidden="true" />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="whitespace-nowrap text-xs font-semibold text-[#0F172A]">
                        {node.label}
                      </span>
                      {typeof ms === "number" && (
                        <span className="font-mono-data whitespace-nowrap text-[11px] opacity-85">
                          {ms.toFixed(1)}ms
                        </span>
                      )}
                    </div>
                    <div className="whitespace-nowrap text-[11px] opacity-80">{node.detail}</div>
                  </div>
                </div>
                {index < NODES.length - 1 && (
                  <ChevronRight className="h-4 w-4 shrink-0 text-[#94A3B8]" aria-hidden="true" />
                )}
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

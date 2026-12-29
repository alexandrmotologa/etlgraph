import type {
  AnalysisResponse,
  AnomalyPolicyAction,
  CleanRecord,
  CommitResponse,
  DateLocaleOption,
  DemoDataset,
  HealthResponse,
  PaginatedResponse,
  PreviewResponse,
  QuarantineRecord,
  TargetSchemaSpec,
  BatchSummary,
} from "./types";

const WORKSPACE_STORAGE_KEY = "etlgraph_workspace_id";

export function getWorkspaceId(): string {
  if (typeof window === "undefined") return "demo";
  const existing = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
  if (existing && /^[a-zA-Z0-9_-]{3,64}$/.test(existing)) {
    return existing;
  }
  return "demo";
}

function buildHeaders(extra?: Record<string, string>): Record<string, string> {
  return {
    "X-Workspace-Id": getWorkspaceId(),
    ...extra,
  };
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as { detail?: string };
    if (data?.detail) return data.detail;
  } catch {
    // Fallback to HTTP status text.
  }
  return `Request failed (${res.status} ${res.statusText})`;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch("/api/health", { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<HealthResponse>;
}

export async function fetchSchemas(): Promise<TargetSchemaSpec[]> {
  const res = await fetch("/api/schemas", { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  const data = (await res.json()) as { schemas: TargetSchemaSpec[] };
  return data.schemas;
}

export async function fetchDatasets(): Promise<DemoDataset[]> {
  const res = await fetch("/api/datasets", { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  const data = (await res.json()) as { datasets: DemoDataset[] };
  return data.datasets;
}

export interface StreamCallbacks {
  onNodeCompleted: (node: string, durationMs: number) => void;
  onInterruptRequired: (batchId: string) => void;
  onComplete: (analysis: AnalysisResponse) => void;
  onError: (message: string) => void;
}

async function consumeSseStream(res: Response, callbacks: StreamCallbacks): Promise<void> {
  if (!res.ok) {
    throw new Error(await parseError(res));
  }
  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error("Streaming response body is unavailable.");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  const processBlock = (block: string) => {
    const lines = block.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];
    for (const rawLine of lines) {
      const line = rawLine.trimEnd();
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    const rawData = dataLines.join("\n");
    const payload = JSON.parse(rawData);

    if (eventName === "node_completed") {
      callbacks.onNodeCompleted(String(payload.node), Number(payload.duration_ms || 0));
    } else if (eventName === "interrupt_required") {
      callbacks.onInterruptRequired(String(payload.batch_id));
    } else if (eventName === "analysis_complete") {
      callbacks.onComplete(payload as AnalysisResponse);
    } else if (eventName === "error") {
      callbacks.onError(String(payload.message || "Pipeline execution failed."));
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let splitIdx = buffer.indexOf("\n\n");
    while (splitIdx !== -1) {
      const block = buffer.slice(0, splitIdx);
      buffer = buffer.slice(splitIdx + 2);
      if (block.trim()) processBlock(block);
      splitIdx = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }
}

export async function streamAnalyzeDataset(
  params: {
    datasetId: string;
    targetSchema: string;
    dateLocale: DateLocaleOption;
  },
  callbacks: StreamCallbacks,
): Promise<void> {
  const res = await fetch("/api/batches/analyze/stream", {
    method: "POST",
    headers: buildHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({
      dataset_id: params.datasetId,
      target_schema: params.targetSchema,
      date_locale: params.dateLocale,
    }),
  });
  await consumeSseStream(res, callbacks);
}

export async function streamUploadFile(
  params: {
    file: File;
    targetSchema: string;
    dateLocale: DateLocaleOption;
  },
  callbacks: StreamCallbacks,
): Promise<void> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("target_schema", params.targetSchema);
  form.append("date_locale", params.dateLocale);

  const res = await fetch("/api/batches/upload/stream", {
    method: "POST",
    headers: buildHeaders(),
    body: form,
  });
  await consumeSseStream(res, callbacks);
}

export async function previewBatch(
  batchId: string,
  payload: {
    mapping_overrides: Record<string, string | null>;
    date_locale: DateLocaleOption;
    policies: Record<string, AnomalyPolicyAction>;
  },
): Promise<PreviewResponse> {
  const res = await fetch(`/api/batches/${encodeURIComponent(batchId)}/preview`, {
    method: "POST",
    headers: buildHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<PreviewResponse>;
}

export async function commitBatch(
  batchId: string,
  payload: {
    mapping_overrides: Record<string, string | null>;
    date_locale: DateLocaleOption;
    policies: Record<string, AnomalyPolicyAction>;
    reviewer_note?: string;
  },
): Promise<CommitResponse> {
  const res = await fetch(`/api/batches/${encodeURIComponent(batchId)}/commit`, {
    method: "POST",
    headers: buildHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<CommitResponse>;
}

export async function fetchBatches(
  limit = 25,
  offset = 0,
): Promise<PaginatedResponse<BatchSummary>> {
  const res = await fetch(`/api/batches?limit=${limit}&offset=${offset}`, {
    headers: buildHeaders(),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<PaginatedResponse<BatchSummary>>;
}

export async function fetchQuarantine(params: {
  batchId?: string;
  issueCode?: string;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<QuarantineRecord>> {
  const qs = new URLSearchParams();
  if (params.batchId) qs.set("batch_id", params.batchId);
  if (params.issueCode) qs.set("issue_code", params.issueCode);
  qs.set("limit", String(params.limit ?? 25));
  qs.set("offset", String(params.offset ?? 0));

  const res = await fetch(`/api/quarantine?${qs.toString()}`, {
    headers: buildHeaders(),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<PaginatedResponse<QuarantineRecord>>;
}

export async function fetchRecords(params: {
  batchId?: string;
  targetSchema?: string;
  q?: string;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<CleanRecord>> {
  const qs = new URLSearchParams();
  if (params.batchId) qs.set("batch_id", params.batchId);
  if (params.targetSchema) qs.set("target_schema", params.targetSchema);
  if (params.q) qs.set("q", params.q);
  qs.set("limit", String(params.limit ?? 25));
  qs.set("offset", String(params.offset ?? 0));

  const res = await fetch(`/api/records?${qs.toString()}`, {
    headers: buildHeaders(),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<PaginatedResponse<CleanRecord>>;
}

export async function downloadExport(
  batchId: string,
  fmt: "csv" | "sql" | "jsonl" | "quarantine_csv",
  fallbackName: string,
): Promise<void> {
  const res = await fetch(`/api/exports/${encodeURIComponent(batchId)}/${fmt}`, {
    headers: buildHeaders(),
  });
  if (!res.ok) throw new Error(await parseError(res));

  const disposition = res.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/i);
  const filename = match?.[1] || fallbackName;

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

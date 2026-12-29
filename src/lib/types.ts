export type FieldDataType =
  | "string"
  | "email"
  | "date"
  | "money"
  | "iban"
  | "phone"
  | "country"
  | "id";

export type DateLocaleOption = "auto" | "DMY" | "MDY";
export type AnomalyPolicyAction =
  | "auto_fix"
  | "quarantine"
  | "skip_duplicate"
  | "keep_flagged";

export interface TargetFieldSpec {
  name: string;
  label: string;
  data_type: FieldDataType;
  required: boolean;
  primary_key: boolean;
  sql_type: string;
  synonyms: string[];
}

export interface TargetSchemaSpec {
  id: string;
  name: string;
  description: string;
  table_name: string;
  primary_key: string;
  fields: TargetFieldSpec[];
}

export interface DemoDataset {
  id: string;
  title: string;
  description: string;
  filename: string;
  source_format: "csv" | "tsv" | "json";
  target_schema: string;
  highlights: string[];
}

export interface MappingEntry {
  source_column: string;
  target_field: string | null;
  confidence: number;
  confidence_pct: number;
  signals: {
    header_similarity: number;
    value_pattern: number;
    uniqueness_fit: number;
  };
  inferred_type: string;
  null_pct: number;
  unique_pct: number;
  sample_values: string[];
  method: "deterministic" | "llm_tiebreak" | "human_override";
  needs_review: boolean;
  duplicate_target: boolean;
  reason: string | null;
}

export interface RowCellDiff {
  field: string;
  source_column: string | null;
  raw: string;
  clean: string;
  status: "unchanged" | "fixed" | "warning" | "error";
  issue_code: string | null;
  message: string | null;
}

export interface RowIssue {
  code: string;
  field: string;
  message: string;
}

export interface AuditedRow {
  row_index: number;
  record_key: string;
  action: "clean" | "fixed" | "quarantine" | "skip_duplicate";
  raw: Record<string, string>;
  normalized: Record<string, string | number | null>;
  rag_text: string;
  cells: RowCellDiff[];
  issues: RowIssue[];
}

export interface AnomalySummary {
  code: string;
  label: string;
  count: number;
  policy: AnomalyPolicyAction;
}

export interface BatchCounts {
  total_rows: number;
  clean_rows: number;
  fixed_rows: number;
  quarantined_rows: number;
  duplicates_skipped: number;
}

export interface AnalysisResponse {
  batch_id: string;
  workspace_id: string;
  filename: string;
  source_format: string;
  encoding_used: string;
  delimiter_used: string;
  target_schema: string;
  status: "processing" | "awaiting_review" | "committed" | "failed";
  paused_at_hitl: boolean;
  gate_reasons: string[];
  date_locale: DateLocaleOption;
  date_locales: Record<string, { locale: string; ambiguous: boolean; mixed: boolean }>;
  duplicate_targets: string[];
  confidence_threshold: number;
  llm_tiebreak_active: boolean;
  mappings: MappingEntry[];
  anomalies: AnomalySummary[];
  policies: Record<string, AnomalyPolicyAction>;
  counts: BatchCounts;
  rows: AuditedRow[];
  node_timings_ms: Record<string, number>;
}

export interface PreviewResponse {
  batch_id: string;
  target_schema: string;
  date_locale: DateLocaleOption;
  date_locales: Record<string, { locale: string; ambiguous: boolean; mixed: boolean }>;
  duplicate_targets: string[];
  mappings: MappingEntry[];
  anomalies: AnomalySummary[];
  policies: Record<string, AnomalyPolicyAction>;
  counts: BatchCounts;
  rows: AuditedRow[];
}

export interface BatchSummary {
  batch_id: string;
  workspace_id: string;
  filename: string;
  source_format: string;
  target_schema: string;
  status: string;
  total_rows: number;
  clean_rows: number;
  fixed_rows: number;
  quarantined_rows: number;
  duplicates_skipped: number;
  encoding_used: string;
  delimiter_used: string;
  date_locale: string;
  created_at: string;
  updated_at: string;
  committed_at: string | null;
}

export interface CommitResponse {
  batch: BatchSummary;
  mappings: MappingEntry[];
  anomalies: AnomalySummary[];
  policies: Record<string, AnomalyPolicyAction>;
  counts: BatchCounts;
  rows: AuditedRow[];
  date_locales: Record<string, { locale: string; ambiguous: boolean; mixed: boolean }>;
  duplicate_targets: string[];
  node_timings_ms: Record<string, number>;
  export_urls: {
    csv: string;
    sql: string;
    jsonl: string;
    quarantine_csv: string;
  };
}

export interface QuarantineRecord {
  id: string;
  batch_id: string;
  workspace_id: string;
  row_index: number;
  raw_json: Record<string, string>;
  attempted_json: Record<string, string | number | null>;
  issues: RowIssue[];
  created_at: string;
}

export interface CleanRecord {
  id: string;
  batch_id: string;
  workspace_id: string;
  target_schema: string;
  record_key: string;
  normalized_json: Record<string, string | number | null>;
  rag_text: string;
  created_at: string;
  updated_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface HealthResponse {
  status: string;
  version: string;
  storage_backend: string;
  schemas_available: number;
  confidence_threshold: number;
  llm_tiebreak_enabled: boolean;
  max_upload_bytes: number;
}

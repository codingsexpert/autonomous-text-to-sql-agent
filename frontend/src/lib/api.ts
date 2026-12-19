export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export interface ModelOption {
  name: string;
  slug: string;
}

export interface ModelsResponse {
  models: ModelOption[];
  default_slug: string | null;
}

export interface StatsResponse {
  total_queries: number;
  cache_hits: number;
  cache_hit_rate: number;
  avg_llm_ms: number;
  avg_db_ms: number;
  avg_retries: number;
  cache_entries: number;
  cache_total_hits: number;
  total_input_tokens?: number;
  total_output_tokens?: number;
  total_tokens?: number;
  total_cost_usd?: number;
  avg_confidence?: number;
  positive_feedback?: number;
  negative_feedback?: number;
}

export interface HistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface DatabaseOption {
  id: string;
  name: string;
  is_default: boolean;
}

export interface SchemaColumn {
  name: string;
  type: string;
}

export interface SchemaTable {
  name: string;
  row_count: number;
  columns: SchemaColumn[];
  samples: Record<string, unknown>[];
}

export interface SchemaResponse {
  db_id: string;
  tables: SchemaTable[];
  ddl: string;
}

export interface QueryResponse {
  ok: boolean;
  log_id?: number | null;
  sql: string;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  retries: number;
  db_time_ms: number;
  llm_time_ms: number;
  total_time_ms: number;
  is_cached: boolean;
  error: string | null;
  model_used: string;
  rewritten_question: string;
  empty_retry_used: boolean;
  answer_summary?: string;
  assumptions?: string[];
  confidence?: number;
  chart_type?: string;
  needs_clarification?: boolean;
  clarification_question?: string | null;
  input_tokens?: number;
  output_tokens?: number;
  estimated_cost_usd?: number;
  follow_ups?: string[];
}

export async function fetchHealth(): Promise<{
  status: string;
  api_key_configured: boolean;
  db_exists: boolean;
}> {
  const res = await fetch(`${API_BASE}/api/health`, { cache: "no-store" });
  if (!res.ok) throw new Error("Backend unreachable");
  return res.json();
}

export async function fetchModels(): Promise<ModelsResponse> {
  const res = await fetch(`${API_BASE}/api/models`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load models");
  return res.json();
}

export async function fetchStats(): Promise<StatsResponse> {
  const res = await fetch(`${API_BASE}/api/stats`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load stats");
  return res.json();
}

export async function clearQueryCache(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/cache/clear`, { method: "POST" });
  if (!res.ok) throw new Error("Failed to clear cache");
}

export async function submitFeedback(
  log_id: number,
  rating: 1 | -1
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ log_id, rating }),
  });
  if (!res.ok) throw new Error("Failed to save feedback");
}

export async function fetchDatabases(): Promise<{
  databases: DatabaseOption[];
  default_id: string;
}> {
  const res = await fetch(`${API_BASE}/api/databases`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to load databases");
  return res.json();
}

export async function fetchSchema(dbId: string): Promise<SchemaResponse> {
  const res = await fetch(
    `${API_BASE}/api/schema?db_id=${encodeURIComponent(dbId)}`,
    { cache: "no-store" }
  );
  if (!res.ok) throw new Error("Failed to load schema");
  return res.json();
}

export async function uploadCsvFile(file: File): Promise<{
  id: string;
  name: string;
  table: string;
  row_count: number;
  columns: string[];
}> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/api/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail ?? "Upload failed");
  }
  return res.json();
}

export async function runSqlQuery(payload: {
  question: string;
  model_slug: string;
  session_id: string;
  use_cache: boolean;
  db_id?: string;
  history: HistoryMessage[];
}): Promise<QueryResponse> {
  const res = await fetch(`${API_BASE}/api/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Query failed" }));
    throw new Error(err.detail ?? "Query failed");
  }
  return res.json();
}

export async function analyzeSql(payload: {
  sql: string;
  model_slug: string;
  session_id: string;
  db_id?: string;
}): Promise<{ insights: string }> {
  const res = await fetch(`${API_BASE}/api/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Analysis failed" }));
    throw new Error(err.detail ?? "Analysis failed");
  }
  return res.json();
}

export async function transcribeAudioBlob(blob: Blob): Promise<{ text: string }> {
  const form = new FormData();
  form.append("file", blob, "voice.webm");
  const res = await fetch(`${API_BASE}/api/transcribe`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Transcription failed" }));
    throw new Error(err.detail ?? "Transcription failed");
  }
  return res.json();
}

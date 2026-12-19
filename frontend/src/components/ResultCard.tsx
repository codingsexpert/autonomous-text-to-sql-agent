"use client";

import { useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import {
  Check,
  Copy,
  Download,
  Sparkles,
  Zap,
  AlertTriangle,
  Table2,
  BarChart3,
  Loader2,
  Code2,
  ThumbsUp,
  ThumbsDown,
  HelpCircle,
  ChevronDown,
  ChevronUp,
  Search,
} from "lucide-react";
import type { QueryResponse } from "@/lib/api";
import { AutoChart } from "./AutoChart";

interface ResultCardProps {
  originalQuestion: string;
  result: QueryResponse;
  insights: string | null;
  analyzing: boolean;
  onAnalyze: () => void;
  preferredTab?: "table" | "chart";
  feedback?: 1 | -1 | null;
  onFeedback?: (rating: 1 | -1) => void;
  onFollowUp?: (question: string) => void;
}

function downloadCsv(columns: string[], rows: Record<string, unknown>[]) {
  const escape = (val: unknown) => {
    const s = val === null || val === undefined ? "" : String(val);
    return `"${s.replaceAll('"', '""')}"`;
  };
  const lines = [
    columns.map(escape).join(","),
    ...rows.map((r) => columns.map((c) => escape(r[c])).join(",")),
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "sql_agent_results.csv";
  a.click();
  URL.revokeObjectURL(url);
}

export function ResultCard({
  originalQuestion,
  result,
  insights,
  analyzing,
  onAnalyze,
  preferredTab,
  feedback,
  onFeedback,
  onFollowUp,
}: ResultCardProps) {
  const isScalarKpi =
    result.ok && result.rows.length === 1 && result.columns.length === 1;
  const [copied, setCopied] = useState(false);
  const [sqlOpen, setSqlOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [tab, setTab] = useState<"table" | "chart">(
    preferredTab ?? (isScalarKpi ? "chart" : "table")
  );

  useEffect(() => {
    if (preferredTab) setTab(preferredTab);
  }, [preferredTab]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return result.rows;
    return result.rows.filter((row) =>
      result.columns.some((col) =>
        String(row[col] ?? "").toLowerCase().includes(q)
      )
    );
  }, [result.rows, result.columns, search]);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(result.sql);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  // Ambiguity clarification card
  if (result.needs_clarification && result.clarification_question) {
    return (
      <div className="space-y-2 rounded-2xl border border-amber-200 bg-amber-50/80 p-4">
        <div className="flex items-center gap-2 text-sm font-medium text-amber-800">
          <HelpCircle className="h-4 w-4 shrink-0" />
          <span>Need a quick clarification</span>
        </div>
        <p className="text-sm text-amber-900">{result.clarification_question}</p>
      </div>
    );
  }

  if (!result.ok) {
    return (
      <div className="space-y-3 rounded-2xl border border-rose-200 bg-rose-50/80 p-4">
        <div className="flex items-center gap-2 text-sm font-medium text-rose-700">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>Query failed after {result.retries} retries</span>
        </div>
        <p className="text-xs leading-relaxed text-rose-600">{result.error}</p>
        {result.sql && (
          <pre className="overflow-x-auto rounded-xl border border-rose-200 bg-white p-3 font-mono text-xs text-slate-700">
            {result.sql}
          </pre>
        )}
      </div>
    );
  }

  const showRewritten =
    result.rewritten_question &&
    result.rewritten_question.trim().toLowerCase() !==
      originalQuestion.trim().toLowerCase();

  const totalTokens = (result.input_tokens ?? 0) + (result.output_tokens ?? 0);

  return (
    <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-[0_1px_3px_rgba(15,23,42,0.04)] sm:p-5">
      {/* Grounded Answer Summary leads first */}
      {result.answer_summary && (
        <p className="text-sm font-medium leading-relaxed text-slate-900">
          {result.answer_summary}
        </p>
      )}

      {showRewritten && (
        <p className="text-xs text-slate-500">
          Interpreted as:{" "}
          <span className="italic text-slate-700">
            {result.rewritten_question}
          </span>
        </p>
      )}

      {/* Toolbar: View Switcher + Filter + Actions */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-0.5">
            <button
              onClick={() => setTab("table")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
                tab === "table"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <Table2 className="h-3.5 w-3.5" />
              Table
            </button>
            <button
              onClick={() => setTab("chart")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition ${
                tab === "chart"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              Chart
            </button>
          </div>

          <button
            onClick={() => setSqlOpen((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
          >
            <Code2 className="h-3.5 w-3.5 text-slate-400" />
            {sqlOpen ? "Hide SQL" : "SQL"}
            {sqlOpen ? (
              <ChevronUp className="h-3 w-3 text-slate-400" />
            ) : (
              <ChevronDown className="h-3 w-3 text-slate-400" />
            )}
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          {onFeedback && result.log_id && (
            <div className="inline-flex items-center rounded-lg border border-slate-200 bg-white p-0.5">
              <button
                onClick={() => onFeedback(1)}
                title="Accurate SQL (adds to verified few-shot pool)"
                className={`rounded-md p-1.5 transition ${
                  feedback === 1
                    ? "bg-emerald-100 text-emerald-700"
                    : "text-slate-400 hover:bg-slate-100 hover:text-emerald-600"
                }`}
              >
                <ThumbsUp className="h-3.5 w-3.5" />
              </button>
              <button
                onClick={() => onFeedback(-1)}
                title="Inaccurate SQL"
                className={`rounded-md p-1.5 transition ${
                  feedback === -1
                    ? "bg-rose-100 text-rose-700"
                    : "text-slate-400 hover:bg-slate-100 hover:text-rose-600"
                }`}
              >
                <ThumbsDown className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <button
            onClick={() => downloadCsv(result.columns, filteredRows)}
            disabled={filteredRows.length === 0}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" />
            CSV
          </button>
          <button
            onClick={onAnalyze}
            disabled={analyzing || Boolean(insights)}
            className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-700 transition hover:bg-emerald-100 disabled:opacity-60"
          >
            {analyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
            )}
            {insights ? "Analyzed" : "Analyze Plan"}
          </button>
        </div>
      </div>

      {/* Collapsible SQL Drawer */}
      {sqlOpen && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50">
          <div className="flex items-center justify-between border-b border-slate-200 bg-slate-100/70 px-3 py-1.5">
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Read-Only SQLite Query
            </span>
            <button
              onClick={handleCopy}
              className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] text-slate-600 transition hover:bg-white hover:text-slate-900"
            >
              {copied ? (
                <>
                  <Check className="h-3 w-3 text-emerald-600" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  Copy
                </>
              )}
            </button>
          </div>
          <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-emerald-800">
            {result.sql}
          </pre>
          {result.assumptions && result.assumptions.length > 0 && (
            <div className="flex flex-wrap gap-1.5 border-t border-slate-200/80 bg-white/70 px-3 py-2">
              {result.assumptions.map((a, idx) => (
                <span
                  key={idx}
                  className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] text-slate-500"
                >
                  {a}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Results View */}
      {tab === "table" ? (
        <div className="space-y-2">
          {result.rows.length > 5 && (
            <div className="relative max-w-xs">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter rows..."
                className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 placeholder-slate-400 outline-none transition focus:border-emerald-500 focus:bg-white"
              />
            </div>
          )}
          <div className="max-h-[360px] overflow-auto rounded-xl border border-slate-200 bg-white">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="sticky top-0 bg-slate-50">
                <tr>
                  {result.columns.map((col) => (
                    <th
                      key={col}
                      className="whitespace-nowrap border-b border-slate-200 px-3.5 py-2.5 font-semibold text-slate-700"
                    >
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filteredRows.map((row, idx) => (
                  <tr
                    key={idx}
                    className={`border-b border-slate-100 transition hover:bg-emerald-50/40 last:border-b-0 ${
                      idx % 2 === 1 ? "bg-slate-50/40" : "bg-white"
                    }`}
                  >
                    {result.columns.map((col) => (
                      <td
                        key={col}
                        className="whitespace-nowrap px-3.5 py-2 font-mono tabular-nums text-slate-700"
                      >
                        {row[col] === null || row[col] === undefined
                          ? "—"
                          : String(row[col])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <AutoChart columns={result.columns} rows={result.rows} />
      )}

      {/* Grounded AI DBA Insights (Markdown) */}
      {insights && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-emerald-800">
            <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
            AI DBA Insights (Real SQLite EXPLAIN QUERY PLAN)
          </div>
          <div className="space-y-2 text-xs leading-relaxed text-slate-700 [&_code]:rounded [&_code]:bg-white [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-[11px] [&_code]:text-emerald-800 [&_li]:ml-4 [&_li]:list-disc [&_p]:leading-relaxed [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:border [&_pre]:border-emerald-200 [&_pre]:bg-white [&_pre]:p-2.5 [&_pre_code]:bg-transparent [&_pre_code]:p-0 [&_strong]:font-semibold [&_strong]:text-slate-900">
            <ReactMarkdown>{insights}</ReactMarkdown>
          </div>
        </div>
      )}

      {/* Subtle Telemetry Footer */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-slate-100 pt-2.5 text-[11px] text-slate-400">
        {result.is_cached ? (
          <span className="inline-flex items-center gap-1 font-medium text-emerald-600">
            <Zap className="h-3 w-3" />
            Cache hit
          </span>
        ) : (
          <span className="font-medium text-slate-500">{result.model_used}</span>
        )}
        {typeof result.confidence === "number" && (
          <span className="tabular-nums">
            {Math.round(result.confidence * 100)}% conf
          </span>
        )}
        <span className="font-mono tabular-nums">
          LLM {result.llm_time_ms.toFixed(0)}ms
        </span>
        <span className="font-mono tabular-nums">
          DB {result.db_time_ms.toFixed(1)}ms
        </span>
        {result.retries > 0 && (
          <span className="font-medium text-amber-600">
            {result.retries} {result.retries === 1 ? "retry" : "retries"}
          </span>
        )}
        {totalTokens > 0 && (
          <span className="font-mono tabular-nums">
            {totalTokens.toLocaleString()} tok
          </span>
        )}
        <span className="ml-auto tabular-nums">
          {filteredRows.length}
          {filteredRows.length !== result.row_count
            ? ` / ${result.row_count}`
            : ""}{" "}
          {result.row_count === 1 ? "row" : "rows"}
        </span>
      </div>

      {/* Follow-up Suggestion Chips */}
      {onFollowUp && result.follow_ups && result.follow_ups.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Follow up:
          </span>
          {result.follow_ups.map((q) => (
            <button
              key={q}
              onClick={() => onFollowUp(q)}
              className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-600 transition hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-800"
            >
              {q}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

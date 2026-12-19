"use client";

import {
  Database,
  Trash2,
  Zap,
  Cpu,
  Activity,
  ShieldCheck,
  RefreshCw,
  X,
  Upload,
  FolderOpen,
} from "lucide-react";
import { useRef } from "react";
import type { DatabaseOption, ModelOption, StatsResponse } from "@/lib/api";

interface SidebarProps {
  models: ModelOption[];
  selectedModel: string;
  onModelChange: (slug: string) => void;
  databases: DatabaseOption[];
  selectedDbId: string;
  onDbChange: (dbId: string) => void;
  onUploadCsv: (file: File) => void;
  onOpenSchema: () => void;
  useCache: boolean;
  onToggleCache: () => void;
  onClearChat: () => void;
  onClearCache: () => void;
  onQuickPrompt: (prompt: string) => void;
  stats: StatsResponse | null;
  backendOk: boolean | null;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

const QUICK_PROMPTS = [
  "Top 5 run scorers in IPL 2024",
  "Most wickets by a bowler in 2023",
  "RCB total wins across 2021 to 2024",
  "Top 5 venues by number of matches",
];

export function Sidebar({
  models,
  selectedModel,
  onModelChange,
  databases,
  selectedDbId,
  onDbChange,
  onUploadCsv,
  onOpenSchema,
  useCache,
  onToggleCache,
  onClearChat,
  onClearCache,
  onQuickPrompt,
  stats,
  backendOk,
  mobileOpen = false,
  onCloseMobile,
}: SidebarProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  return (
    <>
      {/* Mobile Backdrop */}
      {mobileOpen && (
        <div
          onClick={onCloseMobile}
          className="fixed inset-0 z-30 bg-slate-900/25 backdrop-blur-[1px] lg:hidden"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-[285px] shrink-0 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? "translate-x-0 shadow-xl" : "-translate-x-full"
        }`}
      >
        {/* Brand Header */}
        <div className="flex h-14 items-center justify-between border-b border-slate-200 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-emerald-200 bg-emerald-50 text-emerald-600">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-slate-900">
                SQL Agent Studio
              </h1>
              <p className="text-[11px] text-slate-500">IPL 2021–2024</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span
              title={backendOk ? "FastAPI backend online" : "Backend offline"}
              className={`h-2 w-2 rounded-full ${
                backendOk === true
                  ? "bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.6)]"
                  : backendOk === false
                  ? "bg-rose-500"
                  : "bg-slate-300"
              }`}
            />
            {onCloseMobile && (
              <button
                onClick={onCloseMobile}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 lg:hidden"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {/* Dataset Switcher + CSV Upload + Schema Explorer */}
          <section className="space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <Database className="h-3.5 w-3.5" />
              Dataset
            </div>
            <select
              value={selectedDbId}
              onChange={(e) => onDbChange(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none transition focus:border-emerald-500 focus:bg-white"
            >
              {databases.map((db) => (
                <option key={db.id} value={db.id}>
                  {db.name}
                </option>
              ))}
            </select>
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  onUploadCsv(file);
                  e.target.value = "";
                }
              }}
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 transition hover:border-emerald-200 hover:bg-emerald-50 hover:text-emerald-800"
              >
                <Upload className="h-3.5 w-3.5" />
                Upload CSV
              </button>
              <button
                onClick={onOpenSchema}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
              >
                <FolderOpen className="h-3.5 w-3.5" />
                Schema
              </button>
            </div>
          </section>

          {/* Model Configuration */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <Cpu className="h-3.5 w-3.5" />
              Model &amp; Cache
            </div>
            <select
              value={selectedModel}
              onChange={(e) => onModelChange(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-800 outline-none transition focus:border-emerald-500 focus:bg-white"
            >
              {models.map((m) => (
                <option key={m.slug} value={m.slug}>
                  {m.name}
                </option>
              ))}
            </select>

            <button
              onClick={onToggleCache}
              className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 transition hover:border-slate-300 hover:bg-white"
            >
              <span className="inline-flex items-center gap-2">
                <Zap
                  className={`h-3.5 w-3.5 ${
                    useCache ? "text-emerald-600" : "text-slate-400"
                  }`}
                />
                Smart Cache
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                  useCache
                    ? "bg-emerald-100 text-emerald-700"
                    : "bg-slate-200 text-slate-500"
                }`}
              >
                {useCache ? "ON" : "OFF"}
              </span>
            </button>

            <div className="grid grid-cols-2 gap-2">
              <button
                onClick={onClearChat}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                New Chat
              </button>
              <button
                onClick={onClearCache}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Clear Cache
              </button>
            </div>
          </section>

          {/* Clean 2-col Observability Grid */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <Activity className="h-3.5 w-3.5" />
              Observability
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Queries
                </p>
                <p className="mt-0.5 font-mono text-base font-semibold tabular-nums text-slate-900">
                  {stats?.total_queries ?? 0}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Cache Hit
                </p>
                <p className="mt-0.5 font-mono text-base font-semibold tabular-nums text-emerald-600">
                  {stats ? `${stats.cache_hit_rate.toFixed(0)}%` : "0%"}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Avg LLM
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-sky-600">
                  {stats ? `${stats.avg_llm_ms.toFixed(0)}` : "0"}
                  <span className="ml-0.5 text-[10px] font-normal text-slate-400">
                    ms
                  </span>
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Avg DB
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-slate-800">
                  {stats ? `${stats.avg_db_ms.toFixed(1)}` : "0.0"}
                  <span className="ml-0.5 text-[10px] font-normal text-slate-400">
                    ms
                  </span>
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Tokens
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-slate-800">
                  {(stats?.total_tokens ?? 0).toLocaleString()}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-2.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">
                  Est. Cost
                </p>
                <p className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-emerald-700">
                  ${(stats?.total_cost_usd ?? 0).toFixed(4)}
                </p>
              </div>
            </div>
            <div className="flex items-center justify-between px-0.5 text-[11px] text-slate-500">
              <span>
                Conf:{" "}
                <strong className="font-mono font-medium text-slate-700">
                  {stats?.avg_confidence
                    ? `${Math.round(stats.avg_confidence * 100)}%`
                    : "—"}
                </strong>
              </span>
              <span>
                👍 {stats?.positive_feedback ?? 0} · 👎{" "}
                {stats?.negative_feedback ?? 0}
              </span>
            </div>
          </section>

          {/* Quick Prompts */}
          <section className="space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Try Asking
            </p>
            <div className="space-y-1.5">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  onClick={() => {
                    onQuickPrompt(q);
                    onCloseMobile?.();
                  }}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50/60 px-3 py-2 text-left text-xs font-medium text-slate-700 transition hover:border-emerald-200 hover:bg-emerald-50/60 hover:text-emerald-900"
                >
                  {q}
                </button>
              ))}
            </div>
          </section>
        </div>

        {/* Security Footer */}
        <div className="border-t border-slate-200 bg-slate-50/60 px-5 py-3">
          <div className="flex items-center gap-2 text-[11px] text-slate-500">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>Read-Only · AST Guard</span>
          </div>
        </div>
      </aside>
    </>
  );
}

"use client";

import { useEffect, useState } from "react";
import { X, Table2, Loader2, Database } from "lucide-react";
import { fetchSchema, type SchemaResponse } from "@/lib/api";

interface SchemaDrawerProps {
  open: boolean;
  dbId: string;
  dbName: string;
  onClose: () => void;
}

export function SchemaDrawer({ open, dbId, dbName, onClose }: SchemaDrawerProps) {
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    setError(null);
    fetchSchema(dbId)
      .then((data) => {
        if (active) setSchema(data);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load schema");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, dbId]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        onClick={onClose}
        className="absolute inset-0 bg-slate-900/25 backdrop-blur-[1px]"
      />
      <aside className="relative z-10 flex h-full w-full max-w-md flex-col border-l border-slate-200 bg-white shadow-2xl">
        <div className="flex h-14 items-center justify-between border-b border-slate-200 px-5">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-emerald-600" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Schema Explorer
              </h2>
              <p className="text-[11px] text-slate-500">{dbName}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close schema explorer"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {loading && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-emerald-600" />
              Loading tables &amp; sample rows...
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
              {error}
            </div>
          )}

          {!loading &&
            !error &&
            schema?.tables.map((t) => (
              <div
                key={t.name}
                className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50/40"
              >
                <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3.5 py-2.5">
                  <span className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold text-slate-900">
                    <Table2 className="h-3.5 w-3.5 text-emerald-600" />
                    {t.name}
                  </span>
                  <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 font-mono text-[10px] text-slate-500">
                    {t.row_count.toLocaleString()} rows
                  </span>
                </div>

                <div className="divide-y divide-slate-100 bg-white">
                  {t.columns.map((c) => (
                    <div
                      key={c.name}
                      className="flex items-center justify-between px-3.5 py-1.5 text-xs"
                    >
                      <span className="font-mono text-slate-700">{c.name}</span>
                      <span className="font-mono text-[10px] uppercase text-slate-400">
                        {c.type}
                      </span>
                    </div>
                  ))}
                </div>

                {t.samples.length > 0 && (
                  <div className="border-t border-slate-200 bg-slate-50/60 px-3.5 py-2">
                    <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                      Sample row
                    </p>
                    <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-white p-2 font-mono text-[10px] leading-relaxed text-slate-600">
                      {JSON.stringify(t.samples[0], null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            ))}
        </div>
      </aside>
    </div>
  );
}

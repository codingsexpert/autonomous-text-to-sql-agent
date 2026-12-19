"use client";

import { useEffect, useRef, useState } from "react";
import {
  Send,
  Mic,
  MicOff,
  Loader2,
  Database,
  ShieldCheck,
  Zap,
  Sparkles,
  Menu,
  Plus,
} from "lucide-react";
import {
  fetchHealth,
  fetchModels,
  fetchStats,
  fetchDatabases,
  uploadCsvFile,
  clearQueryCache,
  runSqlQuery,
  analyzeSql,
  submitFeedback,
  transcribeAudioBlob,
  type DatabaseOption,
  type ModelOption,
  type QueryResponse,
  type StatsResponse,
} from "@/lib/api";
import { Sidebar } from "./Sidebar";
import { ResultCard } from "./ResultCard";
import { SchemaDrawer } from "./SchemaDrawer";

interface ChatItem {
  id: string;
  role: "user" | "assistant";
  question: string;
  content?: string;
  result?: QueryResponse;
  insights?: string | null;
  analyzing?: boolean;
  preferredTab?: "table" | "chart";
  feedback?: 1 | -1 | null;
}

const STORAGE_KEY = "sql_agent_chat_history_v1";
const SESSION_KEY = "sql_agent_session_id_v1";

function isChartIntent(text: string): boolean {
  const norm = text.trim().toLowerCase().replace(/[?.!]+$/g, "");
  return [
    "chart",
    "in chart",
    "as chart",
    "as a chart",
    "show chart",
    "show in chart",
    "plot",
    "plot it",
    "graph",
    "in graph",
    "visualize",
    "visualize it",
  ].includes(norm);
}

const HERO_PROMPTS = [
  "Top 5 run scorers in IPL 2024",
  "Most wickets by a bowler in 2023",
  "RCB total wins across 2021 to 2024",
  "Which team won the most matches in 2022?",
];

export function ChatWorkspace() {
  const [models, setModels] = useState<ModelOption[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [databases, setDatabases] = useState<DatabaseOption[]>([
    { id: "ipl", name: "IPL 2021–2024 (Default)", is_default: true },
  ]);
  const [selectedDbId, setSelectedDbId] = useState<string>("ipl");
  const [schemaOpen, setSchemaOpen] = useState(false);
  const [useCache, setUseCache] = useState(true);
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [backendOk, setBackendOk] = useState<boolean | null>(null);

  const [messages, setMessages] = useState<ChatItem[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const sessionIdRef = useRef<string>(`web-${Date.now()}`);
  const hydratedRef = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  useEffect(() => {
    try {
      const savedSession = window.localStorage.getItem(SESSION_KEY);
      if (savedSession) {
        sessionIdRef.current = savedSession;
      } else {
        window.localStorage.setItem(SESSION_KEY, sessionIdRef.current);
      }
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed)) setMessages(parsed);
      }
    } catch {
      // ignore storage errors
    } finally {
      hydratedRef.current = true;
    }
  }, []);

  useEffect(() => {
    if (!hydratedRef.current) return;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
    } catch {
      // ignore quota errors
    }
  }, [messages]);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 2200);
  };

  const refreshStats = async () => {
    try {
      const s = await fetchStats();
      setStats(s);
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        const [h, m, s, d] = await Promise.all([
          fetchHealth(),
          fetchModels(),
          fetchStats(),
          fetchDatabases(),
        ]);
        if (!mounted) return;
        setBackendOk(h.status === "ok" && h.api_key_configured);
        setModels(m.models);
        setSelectedModel(m.default_slug ?? m.models[0]?.slug ?? "");
        setStats(s);
        setDatabases(d.databases);
        setSelectedDbId(d.default_id);
      } catch {
        if (mounted) setBackendOk(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const handleSubmit = async (rawPrompt?: string) => {
    const question = (rawPrompt ?? input).trim();
    if (!question || loading) return;

    if (isChartIntent(question)) {
      const lastResultIdx = [...messages]
        .map((m, i) => ({ m, i }))
        .reverse()
        .find(({ m }) => m.role === "assistant" && m.result?.ok)?.i;
      if (lastResultIdx !== undefined) {
        setInput("");
        setMessages((prev) =>
          prev.map((m, i) =>
            i === lastResultIdx ? { ...m, preferredTab: "chart" } : m
          )
        );
        showToast("Switched latest result to Chart view (0ms)");
        return;
      }
    }

    const modelToUse = selectedModel || models[0]?.slug;
    if (!modelToUse) {
      showToast("Backend is still connecting...");
      return;
    }

    setInput("");
    const userItem: ChatItem = {
      id: `u-${Date.now()}`,
      role: "user",
      question,
      content: question,
    };

    const history = messages
      .filter((m) => (m.role === "user" && m.content) || m.result?.sql)
      .slice(-6)
      .map((m) => ({
        role: m.role,
        content: m.role === "user" ? m.content ?? "" : m.result?.sql ?? "",
      }));

    setMessages((prev) => [...prev, userItem]);
    setLoading(true);

    try {
      const result = await runSqlQuery({
        question,
        model_slug: modelToUse,
        session_id: sessionIdRef.current,
        use_cache: useCache,
        db_id: selectedDbId,
        history,
      });

      const assistantItem: ChatItem = {
        id: `a-${Date.now()}`,
        role: "assistant",
        question,
        result,
        insights: null,
        analyzing: false,
      };
      setMessages((prev) => [...prev, assistantItem]);
      refreshStats();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unexpected error";
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          question,
          result: {
            ok: false,
            sql: "",
            columns: [],
            rows: [],
            row_count: 0,
            retries: 0,
            db_time_ms: 0,
            llm_time_ms: 0,
            total_time_ms: 0,
            is_cached: false,
            error: message,
            model_used: modelToUse,
            rewritten_question: question,
            empty_retry_used: false,
          },
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleFeedback = async (
    itemId: string,
    logId: number,
    rating: 1 | -1
  ) => {
    try {
      await submitFeedback(logId, rating);
      setMessages((prev) =>
        prev.map((m) => (m.id === itemId ? { ...m, feedback: rating } : m))
      );
      refreshStats();
      showToast(
        rating === 1
          ? "Saved! Added to verified few-shot pool."
          : "Feedback saved for eval review."
      );
    } catch {
      showToast("Could not save feedback.");
    }
  };

  const handleAnalyze = async (itemId: string, sql: string) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === itemId ? { ...m, analyzing: true } : m))
    );
    try {
      const { insights } = await analyzeSql({
        sql,
        model_slug: selectedModel || models[0]?.slug || "",
        session_id: sessionIdRef.current,
        db_id: selectedDbId,
      });
      setMessages((prev) =>
        prev.map((m) =>
          m.id === itemId ? { ...m, insights, analyzing: false } : m
        )
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Analysis failed");
      setMessages((prev) =>
        prev.map((m) => (m.id === itemId ? { ...m, analyzing: false } : m))
      );
    }
  };

  const toggleVoice = async () => {
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setRecording(false);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        setTranscribing(true);
        try {
          const { text } = await transcribeAudioBlob(blob);
          setInput(text);
          showToast("Voice transcribed!");
        } catch (err) {
          showToast(err instanceof Error ? err.message : "Transcription failed");
        } finally {
          setTranscribing(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch {
      showToast("Microphone permission denied.");
    }
  };

  const handleClearCache = async () => {
    try {
      await clearQueryCache();
      await refreshStats();
      showToast("Query cache cleared.");
    } catch {
      showToast("Failed to clear cache.");
    }
  };

  const clearChatHistory = () => {
    setMessages([]);
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
  };

  const handleUploadCsv = async (file: File) => {
    try {
      showToast(`Importing ${file.name}...`);
      const created = await uploadCsvFile(file);
      const d = await fetchDatabases();
      setDatabases(d.databases);
      setSelectedDbId(created.id);
      showToast(`Loaded '${created.table}' (${created.row_count} rows)`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "CSV upload failed");
    }
  };

  const activeDbName =
    databases.find((d) => d.id === selectedDbId)?.name ?? "IPL 2021–2024";

  const activeModelName =
    models.find((m) => m.slug === selectedModel)?.name ?? "Connecting...";

  return (
    <div className="flex min-h-screen bg-[#f8fafc] lg:h-screen lg:overflow-hidden">
      <SchemaDrawer
        open={schemaOpen}
        dbId={selectedDbId}
        dbName={activeDbName}
        onClose={() => setSchemaOpen(false)}
      />
      <Sidebar
        models={models}
        selectedModel={selectedModel}
        onModelChange={setSelectedModel}
        databases={databases}
        selectedDbId={selectedDbId}
        onDbChange={(id) => {
          setSelectedDbId(id);
          showToast("Switched dataset");
        }}
        onUploadCsv={handleUploadCsv}
        onOpenSchema={() => setSchemaOpen(true)}
        useCache={useCache}
        onToggleCache={() => setUseCache((v) => !v)}
        onClearChat={clearChatHistory}
        onClearCache={handleClearCache}
        onQuickPrompt={(q) => handleSubmit(q)}
        stats={stats}
        backendOk={backendOk}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <main className="relative flex flex-1 flex-col lg:overflow-hidden">
        {/* Clean SaaS Top Bar */}
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open menu"
              className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="text-sm font-semibold text-slate-900">
              IPL Analytics Copilot
            </span>
            <span className="hidden rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-medium text-slate-600 sm:inline-flex">
              {activeModelName}
            </span>
          </div>
          <button
            onClick={clearChatHistory}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
          >
            <Plus className="h-3.5 w-3.5" />
            New Chat
          </button>
        </header>

        {/* Toast */}
        {toast && (
          <div className="pointer-events-none fixed right-6 top-16 z-50 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-800 shadow-lg">
            {toast}
          </div>
        )}

        {/* Chat Stream */}
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
          <div className="mx-auto max-w-4xl space-y-6">
            {messages.length === 0 ? (
              <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
                <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Read-Only AST Guard · Self-Healing Loop · Grounded DBA
                </div>
                <h2 className="max-w-xl text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">
                  Ask IPL data in plain English.
                </h2>
                <p className="mt-3 max-w-lg text-sm leading-relaxed text-slate-600">
                  Generates safe SQLite queries, catches syntax and empty-result
                  errors automatically, caches repeat questions, and visualizes
                  results instantly.
                </p>

                <div className="mt-8 grid w-full max-w-2xl grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {HERO_PROMPTS.map((q) => (
                    <button
                      key={q}
                      onClick={() => handleSubmit(q)}
                      className="group flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 text-left text-xs font-medium text-slate-700 shadow-[0_1px_3px_rgba(15,23,42,0.03)] transition hover:-translate-y-0.5 hover:border-emerald-300 hover:bg-emerald-50/40 hover:text-slate-900"
                    >
                      <span>{q}</span>
                      <Sparkles className="h-3.5 w-3.5 shrink-0 text-slate-400 transition group-hover:text-emerald-600" />
                    </button>
                  ))}
                </div>

                <div className="mt-8 flex flex-wrap items-center justify-center gap-5 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1.5">
                    <Database className="h-3.5 w-3.5 text-slate-400" />
                    2021–2024 Matches &amp; Deliveries
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Zap className="h-3.5 w-3.5 text-emerald-600" />
                    SQLite Schema-Hashed Cache
                  </span>
                </div>
              </div>
            ) : (
              messages.map((item) =>
                item.role === "user" ? (
                  <div key={item.id} className="flex justify-end">
                    <div className="max-w-xl rounded-2xl bg-slate-900 px-4 py-2.5 text-sm text-white shadow-xs">
                      {item.content}
                    </div>
                  </div>
                ) : (
                  <div key={item.id}>
                    {item.result && (
                      <ResultCard
                        originalQuestion={item.question}
                        result={item.result}
                        insights={item.insights ?? null}
                        analyzing={Boolean(item.analyzing)}
                        preferredTab={item.preferredTab}
                        feedback={item.feedback ?? null}
                        onFeedback={
                          item.result.log_id
                            ? (rating) =>
                                handleFeedback(
                                  item.id,
                                  item.result!.log_id!,
                                  rating
                                )
                            : undefined
                        }
                        onAnalyze={() =>
                          handleAnalyze(item.id, item.result!.sql)
                        }
                        onFollowUp={(q) => handleSubmit(q)}
                      />
                    )}
                  </div>
                )
              )
            )}

            {loading && (
              <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
                <div className="flex items-center gap-2.5 text-xs font-medium text-slate-600">
                  <Loader2 className="h-4 w-4 animate-spin text-emerald-600" />
                  <span>
                    Generating SQL, validating read-only AST &amp; synthesizing
                    answer...
                  </span>
                </div>
                <div className="h-4 w-3/4 animate-pulse rounded-md bg-slate-100" />
                <div className="space-y-2 pt-1">
                  <div className="h-8 w-full animate-pulse rounded-lg bg-slate-100" />
                  <div className="h-7 w-full animate-pulse rounded-lg bg-slate-50" />
                  <div className="h-7 w-5/6 animate-pulse rounded-lg bg-slate-50" />
                </div>
              </div>
            )}

            <div ref={endRef} />
          </div>
        </div>

        {/* Sticky Composer */}
        <div className="border-t border-slate-200 bg-white/95 px-4 py-3.5 backdrop-blur sm:px-8">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSubmit();
            }}
            className="mx-auto flex max-w-4xl items-center gap-2 rounded-2xl border border-slate-200 bg-slate-50/70 p-1.5 shadow-[0_2px_10px_rgba(15,23,42,0.04)] transition focus-within:border-emerald-500 focus-within:bg-white"
          >
            <button
              type="button"
              onClick={toggleVoice}
              title={recording ? "Stop recording" : "Voice query (Groq Whisper)"}
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition ${
                recording
                  ? "bg-rose-100 text-rose-600 ring-1 ring-rose-300"
                  : "text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
              }`}
            >
              {transcribing ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : recording ? (
                <MicOff className="h-4 w-4" />
              ) : (
                <Mic className="h-4 w-4" />
              )}
            </button>

            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about players, teams, seasons, wickets, strike rates..."
              className="w-full bg-transparent px-2 text-sm text-slate-900 placeholder-slate-400 outline-none"
            />

            <button
              type="submit"
              disabled={loading || !input.trim()}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 text-xs font-semibold text-white transition hover:bg-emerald-700 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40"
            >
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Run
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}

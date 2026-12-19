<div align="center">

# Autonomous Text-to-SQL Studio

**Natural-language analytics over SQLite with read-only AST guardrails, semantic metric linking, self-healing query loops, grounded `EXPLAIN QUERY PLAN` DBA insights, CSV uploads, and a crisp light-theme Next.js 15 interface.**

![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=next.js)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Read--Only-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-LPU%20Inference-F55036?style=flat-square)
![Tests](https://img.shields.io/badge/pytest-14%20passed-059669?style=flat-square)
![Vercel](https://img.shields.io/badge/Live%20Demo-Vercel-000000?style=flat-square&logo=vercel)

**[Live Demo](https://frontend-ebon-delta-k1krk5bh1x.vercel.app)** · **[Live API Health](https://sql-agent-api.vercel.app/api/health)** · **[API Docs](https://sql-agent-api.vercel.app/docs)**

</div>

---

## Overview

Most Text-to-SQL demos send raw `CREATE TABLE` DDL to an LLM and blindly execute whatever comes back. **Autonomous Text-to-SQL Studio** is built like a production AI system:

- **Strict Read-Only Security:** SQLite opened in URI `mode=ro` with `PRAGMA query_only = ON`, `sqlparse` AST single-`SELECT`/`WITH` validation, mutation/PRAGMA/ATTACH blocking, and execution timeouts.
- **Structured JSON Planning:** The LLM outputs `{ sql, assumptions, chart_type, needs_clarification, clarification_question, confidence }` with safe regex fallback.
- **Dynamic Semantic Layer:** Declarative metric formulas (`strike_rate`, `economy_rate`, `bowling_wickets`, `batting_average`, `win_percentage`, `boundaries`, `dot_balls`) and entity aliases (e.g. `RCB` → both *Royal Challengers Bangalore* and *Royal Challengers Bengaluru*).
- **Dual Self-Healing Loop:** Automatically retries both **SQLite syntax/execution errors** and **0-row semantic errors** (with live DB entity lookup hints).
- **Grounded NL Answer Synthesis:** Returns a concise 1–2 sentence executive summary derived strictly from the executed result rows.
- **Human Feedback Flywheel:** Upvoted (`👍`) queries are stored in SQLite and automatically injected as verified few-shot examples on future queries.
- **Upload Any CSV:** Drag-and-drop any `.csv` (up to 20 MB / 50k rows) to spin up an isolated, sanitized, read-only SQLite database and query it immediately.
- **Real `EXPLAIN QUERY PLAN` AI DBA:** Critiques query performance against the actual SQLite execution plan—not guessed advice.
- **Full Observability:** Tracks LLM latency, DB execution latency, retries, cache hit rate, token usage, estimated USD cost, confidence, and user feedback live in the sidebar.

---

## Architecture

```mermaid
flowchart LR
    U[User / Voice] --> FE["Next.js 15 + TypeScript<br/>(Light Theme · :3000)"]
    FE -->|REST API| API["FastAPI Backend (:8000)<br/>Sliding-Window Rate Limit"]
    API --> RW["Multi-Turn Query Rewriter"]
    RW --> CACHE["SQLite Smart Cache<br/>(Schema Hash + Numeric Guard)"]
    CACHE -->|Hit| DB
    CACHE -->|Miss| SL["Semantic Layer +<br/>Verified Few-Shot Flywheel"]
    SL --> LLM["Groq LPU Inference<br/>(Structured JSON + Fallback)"]
    LLM --> GUARD["sqlparse AST Guard<br/>(Single SELECT/WITH)"]
    GUARD --> DB[("SQLite Read-Only<br/>mode=ro + Timeout")]
    DB -->|Error or 0 Rows| LLM
    DB -->|Rows| SYN["Grounded NL Summary"]
    DB -->|EXPLAIN PLAN| DBA["AI DBA Critique"]
    SYN --> FE
    DBA --> FE
```

---

## Evaluation Benchmark (`golden_dataset.csv`)

Evaluated on **20 hard/brutal IPL SQL questions** (`8 hard`, `12 brutal`) with value-based execution accuracy (`evaluator.py`) and caching disabled:

| Model | Slug | Pass@1 | Final (Self-Healed) | Gain from Self-Healing |
| --- | --- | ---: | ---: | ---: |
| **GPT OSS (20B)** | `openai/gpt-oss-20b` | 10 / 20 (50.0%) | **12 / 20 (60.0%)** | **+10.0%** |
| **Qwen 3.8 (27B)** | `qwen/qwen3.8-27b` | 9 / 20 (45.0%) | 9 / 20 (45.0%) | 0.0% |

> **Key engineering takeaway:** On `GPT OSS (20B)`, the self-healing loop recovered 2 additional hard/brutal queries (`#4` and `#14`) on Retry 1, while the `sqlparse` AST guard safely blocked a malformed multi-statement output on `#20`.

Run the benchmark yourself:

```bash
.venv/bin/python main.py
```

Detailed per-question metrics export to `eval_results.csv`.

---

## Features & UI Highlights

- **Light-Theme Studio UI:** Clean `#f8fafc` slate canvas, crisp white result cards, subtle telemetry footer, mobile slide-over sidebar, and zero dark-mode leftovers.
- **Lead with the Answer:** Grounded NL summary appears first, followed by a collapsible SQL drawer (copy button + assumptions inside).
- **Dynamic AutoChart (Recharts):** Automatically renders **Donut/Pie** (with legend, ≤7 categories), **Bar** (>7 categories), **Area** (2+ numeric columns), or a **KPI Big-Number Card** (1×1 scalar), plus helpful empty-state guidance.
- **Instant UI Intents:** Typing `"in chart"` or `"plot it"` switches the latest result card to the Chart tab in `0ms` with no wasted LLM/DB roundtrip.
- **Interactive Table:** Search/filter rows live, zebra striping, `tabular-nums`, and one-click CSV export.
- **Schema Explorer Drawer:** Browse tables, row counts, column types, and sample rows for any built-in or uploaded CSV dataset.
- **Voice-to-SQL:** Record natural-language questions via browser microphone transcribed with Groq Whisper.
- **Persistent Chat:** Conversations persist across refreshes in `localStorage` and log observability metrics to `chat_logs.db`.

---

## Project Structure

```text
autonomous-text-to-sql-agent/
├── api.py                      # FastAPI server (rate-limited REST API)
├── main.py                     # Core Text-to-SQL pipeline, structured JSON & eval runner
├── models.py                   # Configured Groq model slugs
├── db.py                       # IPL SQLite builder + performance indexes
├── db_logs.py                  # Observability logs, token/cost metrics & few-shot flywheel
├── evaluator.py                # Value-based flexible-column execution evaluator
├── schema.sql                  # Base DDL for ipl_2021_2024.db
├── schema_extractor.py         # Schema printer & de-memorized schema renamer
├── golden_dataset.csv          # 20-question hard/brutal evaluation benchmark
├── core/
│   ├── sql_guard.py            # mode=ro SQLite URI, sqlparse AST guard, timeout & EXPLAIN PLAN
│   ├── semantic_layer.py       # Metric formulas & team alias resolution
│   ├── schema_context.py       # Enriched schema prompting & entity lookup
│   ├── cache.py                # Schema-hashed exact + numeric-guarded similarity cache
│   ├── cost.py                 # Token extraction & estimated USD cost tracking
│   ├── db_manager.py           # Built-in IPL DB + sandboxed CSV -> SQLite uploads
│   └── charts.py               # Legacy Plotly chart helper (for Streamlit UI)
├── frontend/                   # Next.js 15 + TypeScript + Tailwind CSS + Recharts
│   └── src/
│       ├── app/                # layout.tsx, globals.css, page.tsx
│       ├── components/         # ChatWorkspace, Sidebar, ResultCard, AutoChart, SchemaDrawer
│       └── lib/api.ts          # Typed API client
├── tests/test_core.py          # 14 unit tests (security, cache, semantic layer, CSV, eval)
├── .github/workflows/ci.yml    # GitHub Actions CI (pytest + Next.js production build)
├── start.sh                    # One-command local launcher (FastAPI + Next.js)
├── app.py                      # Legacy Streamlit interface
└── requirements.txt            # Pinned Python dependencies
```

---

## Quickstart (Local)

### Prerequisites
- Python **3.11+**
- Node.js **20+** & npm
- A free [Groq API key](https://console.groq.com/keys)

### 1. Clone & configure environment
```bash
git clone https://github.com/codingsexpert/autonomous-text-to-sql-agent.git
cd autonomous-text-to-sql-agent

cp .env.example .env
# Edit .env and set GROQ_API_KEY=gsk_your_key_here
```

### 2. Install backend dependencies
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 3. Install frontend dependencies
```bash
cd frontend && npm install && cd ..
```

### 4. Start both servers
```bash
chmod +x start.sh
./start.sh
```

| Service | URL |
| --- | --- |
| **Next.js Frontend** | `http://127.0.0.1:3000` |
| **FastAPI Health** | `http://127.0.0.1:8000/api/health` |
| **FastAPI Swagger Docs** | `http://127.0.0.1:8000/docs` |

*(Optional legacy UI: `.venv/bin/streamlit run app.py`)*

---

## API Reference

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Backend liveness, API key & DB check |
| `GET` | `/api/models` | List configured Groq models |
| `GET` | `/api/stats` | Latency, cache, token, cost, confidence & feedback KPIs |
| `GET` | `/api/databases` | List default IPL DB + uploaded CSV datasets |
| `GET` | `/api/schema?db_id=ipl` | Inspect tables, row counts, column types & sample rows |
| `POST` | `/api/upload` | Upload `.csv` → sandboxed SQLite DB (rate-limited) |
| `POST` | `/api/query` | Run Text-to-SQL agent & synthesize NL summary (rate-limited) |
| `POST` | `/api/analyze` | Run real `EXPLAIN QUERY PLAN` + AI DBA critique (rate-limited) |
| `POST` | `/api/feedback` | Save thumbs up (`1`) / down (`-1`) for the few-shot flywheel |
| `POST` | `/api/cache/clear` | Clear SQLite query cache |
| `POST` | `/api/transcribe` | Transcribe audio via Groq Whisper |

---

## Testing & CI

```bash
# Backend unit tests (14 passed)
.venv/bin/pytest -v

# Frontend production build (type-check + ESLint + bundle)
cd frontend && npm run build
```

Every push and pull request runs [.github/workflows/ci.yml](.github/workflows/ci.yml) to verify both `pytest` and `next build`.

---

## Deployment Guide

### Frontend → Vercel
1. Import the repo on [Vercel](https://vercel.com).
2. Set **Root Directory** to `frontend`.
3. Add environment variable:
   ```env
   NEXT_PUBLIC_API_URL=https://your-backend-domain.com
   ```
4. Deploy.

### Backend → Render / Railway / Fly.io
1. Deploy repo root using Python 3.12+.
2. Build command: `pip install -r requirements.txt`
3. Start command: `uvicorn api:app --host 0.0.0.0 --port $PORT`
4. Set environment variable `GROQ_API_KEY`.
5. Add your Vercel domain to `allow_origins` in `api.py`.

---

## Security & Notes

- Never commit `.env` (already ignored by `.gitignore`). Rotate API keys immediately if exposed.
- Uploaded CSV datasets live under `uploads/` (gitignored) and are always queried via read-only SQLite URI connections.
- Per-IP sliding-window rate limiting defaults to `30 requests / 60s` on query, analyze, and upload endpoints.

---

## License

Built for learning, experimentation, and production-grade AI engineering showcases.

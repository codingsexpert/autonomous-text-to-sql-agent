"""
api.py - FastAPI backend wrapping the Autonomous Text-to-SQL Agent (v3.1).

Endpoints:
- GET  /api/health        -> liveness check
- GET  /api/models        -> configured Groq models
- GET  /api/stats         -> live observability, tokens, cost, confidence & feedback stats
- GET  /api/databases     -> list default IPL DB + uploaded CSV SQLite databases
- GET  /api/schema        -> inspect tables, columns, row counts & sample rows
- POST /api/upload        -> upload a CSV file to create a sandboxed SQLite DB
- POST /api/cache/clear   -> clear SQLite query cache
- POST /api/query         -> run Text-to-SQL agent (rate-limited, read-only AST guard)
- POST /api/feedback      -> record thumbs up/down feedback for the few-shot flywheel
- POST /api/analyze       -> run real SQLite EXPLAIN QUERY PLAN + AI DBA critique
- POST /api/transcribe    -> transcribe uploaded audio via Groq Whisper
"""

import os
import math
import time
from collections import defaultdict, deque
from typing import Any
from fastapi import FastAPI, HTTPException, UploadFile, File, Request, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, AIMessage

from models import MODELS
from main import (
    get_api_key,
    make_llm,
    load_schema,
    run_agent_query,
    analyze_query_performance,
    transcribe_audio,
    get_query_cache,
)
from core.sql_guard import open_readonly_connection
from core.db_manager import (
    DEFAULT_DB_ID,
    list_databases,
    resolve_db_path,
    import_csv_to_sqlite,
    inspect_schema,
)
from db_logs import log_chat, record_feedback, get_observability_summary

load_dotenv()

app = FastAPI(title="Autonomous Text-to-SQL Agent API", version="3.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://frontend-ebon-delta-k1krk5bh1x.vercel.app",
    ],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory per-IP sliding-window rate limiter (30 requests / 60s)
_RATE_LIMIT = 30
_RATE_WINDOW_S = 60.0
_request_times: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    q = _request_times[ip]
    while q and (now - q[0]) > _RATE_WINDOW_S:
        q.popleft()
    if len(q) >= _RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded (30 requests/minute). Please wait a moment.",
        )
    q.append(now)


def _build_follow_ups(question: str, columns: list[str], db_id: str) -> list[str]:
    """Generate 2-3 instant, zero-latency contextual follow-up prompt chips."""
    q = (question or "").lower()
    suggestions: list[str] = []

    if db_id == DEFAULT_DB_ID:
        if "2024" in q:
            suggestions.append("Compare this with IPL 2023")
        elif "2023" in q:
            suggestions.append("Show the same for IPL 2024")
        elif "2022" in q:
            suggestions.append("Show the same for IPL 2024")

        if any(c in ("batter", "batsman", "player") for c in [x.lower() for x in columns]):
            suggestions.append("Show strike rate for these batters (min 100 balls)")
        elif "bowler" in [x.lower() for x in columns]:
            suggestions.append("Show economy rate for these bowlers")
        elif "winner" in [x.lower() for x in columns] or "team" in q:
            suggestions.append("Break this down by season")
        else:
            suggestions.append("Top 5 run scorers in IPL 2024")
            suggestions.append("Most wickets by a bowler in 2024")
    else:
        if columns:
            suggestions.append(f"Show top 10 rows ordered by {columns[-1]} descending")
            suggestions.append(f"Count total rows grouped by {columns[0]}")

    return suggestions[:2]


class HistoryMessage(BaseModel):
    role: str
    content: str


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1)
    model_slug: str | None = None
    session_id: str = "default-session"
    use_cache: bool = True
    db_id: str = DEFAULT_DB_ID
    history: list[HistoryMessage] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    sql: str = Field(..., min_length=1)
    model_slug: str | None = None
    session_id: str = "default-session"
    db_id: str = DEFAULT_DB_ID


class FeedbackRequest(BaseModel):
    log_id: int
    rating: int = Field(..., ge=-1, le=1)


def _sanitize_value(v: Any) -> Any:
    """Convert NaN/Inf/numpy scalars into JSON-safe Python types."""
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if hasattr(v, "item"):
        try:
            val = v.item()
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                return None
            return val
        except Exception:
            pass
    return v


def _load_schema_for_db(conn, db_id: str) -> str:
    if db_id == DEFAULT_DB_ID:
        return load_schema(conn=conn, enriched=True)
    meta = inspect_schema(conn, sample_rows=3)
    return meta["ddl"]


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "api_key_configured": bool(get_api_key()),
        "db_exists": os.path.exists(resolve_db_path(DEFAULT_DB_ID)),
    }


@app.get("/api/models")
def list_models():
    return {
        "models": [{"name": name, "slug": slug} for name, slug in MODELS],
        "default_slug": MODELS[0][1] if MODELS else None,
    }


@app.get("/api/databases")
def get_databases():
    return {"databases": list_databases(), "default_id": DEFAULT_DB_ID}


@app.get("/api/schema")
def get_schema(db_id: str = Query(default=DEFAULT_DB_ID)):
    try:
        db_path = resolve_db_path(db_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    conn = open_readonly_connection(db_path)
    try:
        info = inspect_schema(conn, sample_rows=3)
        return {"db_id": db_id, **info}
    finally:
        conn.close()


@app.post("/api/upload")
async def upload_csv(request: Request, file: UploadFile = File(...)):
    _check_rate_limit(request)
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="CSV exceeds 20 MB limit.")
    try:
        created = import_csv_to_sqlite(file.filename, content)
        return created
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to import CSV: {e}")


@app.get("/api/stats")
def stats():
    obs = get_observability_summary()
    cache = get_query_cache().stats()
    return {
        **obs,
        "cache_entries": cache["entries"],
        "cache_total_hits": cache["total_hits"],
    }


@app.post("/api/cache/clear")
def clear_cache():
    get_query_cache().clear()
    return {"cleared": True}


@app.post("/api/feedback")
def submit_feedback(req: FeedbackRequest):
    if req.rating not in (1, -1):
        raise HTTPException(status_code=400, detail="rating must be 1 or -1")
    ok = record_feedback(req.log_id, req.rating)
    if not ok:
        raise HTTPException(status_code=404, detail="Log entry not found")
    return {"saved": True, "log_id": req.log_id, "rating": req.rating}


@app.post("/api/query")
def query_agent(request: Request, req: QueryRequest):
    _check_rate_limit(request)
    if not get_api_key():
        raise HTTPException(status_code=400, detail="Missing GROQ_API_KEY in .env")

    try:
        db_path = resolve_db_path(req.db_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    selected_slug = req.model_slug or MODELS[0][1]
    lc_history = []
    for m in req.history:
        if m.role == "user":
            lc_history.append(HumanMessage(content=m.content))
        else:
            lc_history.append(AIMessage(content=m.content))

    log_chat(req.session_id, "user", req.question)

    conn = open_readonly_connection(db_path)
    try:
        llm = make_llm(selected_slug)
        schema = _load_schema_for_db(conn, req.db_id)
        res = run_agent_query(
            question=req.question,
            schema=schema,
            llm=llm,
            conn=conn,
            chat_history=lc_history,
            use_cache=req.use_cache,
            model_slug=selected_slug,
            enable_summary=True,
        )

        df = res["df"]
        columns = list(df.columns) if df is not None else []
        rows = (
            [
                {col: _sanitize_value(val) for col, val in zip(columns, row)}
                for row in df.itertuples(index=False, name=None)
            ]
            if df is not None
            else []
        )

        log_id = None
        if df is not None:
            summary_msg = (
                res["answer_summary"]
                or (
                    f"Cache hit ({res['db_time_ms']:.2f} ms)"
                    if res["is_cached"]
                    else f"Executed in {res['db_time_ms']:.2f} ms"
                )
            )
            log_id = log_chat(
                req.session_id,
                "assistant",
                summary_msg,
                sql_generated=res["sql"],
                model_slug=res["model_used"],
                llm_time_ms=res["llm_time_ms"],
                db_time_ms=res["db_time_ms"],
                retries=res["retries"],
                is_cached=res["is_cached"],
                input_tokens=res["input_tokens"],
                output_tokens=res["output_tokens"],
                estimated_cost_usd=res["estimated_cost_usd"],
                confidence=res["confidence"],
                question_text=res["rewritten_question"] or req.question,
            )

        follow_ups = (
            _build_follow_ups(res["rewritten_question"] or req.question, columns, req.db_id)
            if df is not None
            else []
        )

        return {
            "ok": df is not None,
            "log_id": log_id,
            "sql": res["sql"],
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "retries": res["retries"],
            "db_time_ms": round(res["db_time_ms"], 2),
            "llm_time_ms": round(res["llm_time_ms"], 1),
            "total_time_ms": round(res["total_time_ms"], 1),
            "is_cached": res["is_cached"],
            "error": res["error"],
            "model_used": res["model_used"],
            "rewritten_question": res["rewritten_question"],
            "empty_retry_used": res["empty_retry_used"],
            "answer_summary": res["answer_summary"],
            "assumptions": res["assumptions"],
            "confidence": res["confidence"],
            "chart_type": res["chart_type"],
            "needs_clarification": res["needs_clarification"],
            "clarification_question": res["clarification_question"],
            "input_tokens": res["input_tokens"],
            "output_tokens": res["output_tokens"],
            "estimated_cost_usd": res["estimated_cost_usd"],
            "follow_ups": follow_ups,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@app.post("/api/analyze")
def analyze_sql(request: Request, req: AnalyzeRequest):
    _check_rate_limit(request)
    if not get_api_key():
        raise HTTPException(status_code=400, detail="Missing GROQ_API_KEY in .env")

    try:
        db_path = resolve_db_path(req.db_id)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    selected_slug = req.model_slug or MODELS[0][1]
    conn = open_readonly_connection(db_path)
    try:
        llm = make_llm(selected_slug)
        schema = _load_schema_for_db(conn, req.db_id)
        insights = analyze_query_performance(req.sql, schema, llm, conn=conn)
        log_chat(req.session_id, "system", f"Insights generated: {insights}")
        return {"insights": insights}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)):
    if not get_api_key():
        raise HTTPException(status_code=400, detail="Missing GROQ_API_KEY in .env")
    audio_bytes = await file.read()
    text = transcribe_audio(audio_bytes)
    if not text:
        raise HTTPException(status_code=422, detail="Could not transcribe audio.")
    return {"text": text}

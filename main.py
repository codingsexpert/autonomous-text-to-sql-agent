"""
main.py - Core Autonomous Text-to-SQL Agent & Evaluation Runner (v3).

AI Engineering Upgrades:
- Structured JSON output (`sql`, `assumptions`, `chart_type`, `needs_clarification`,
  `clarification_question`, `confidence`) with safe fallback to regex `clean_sql()`.
- Dynamic Semantic Layer (metric formulas + team aliases via core.semantic_layer).
- Verified Few-Shot Flywheel (retrieves user-upvoted queries from chat_logs.db).
- Grounded NL Answer Synthesis (1-2 sentence summary strictly from returned rows).
- Token & Cost Observability (input/output tokens + estimated USD per query).
- Guarded-similarity SQLite cache (schema-hashed + numeric-token safety).
- Strict read-only SQLite execution & AST-level SQL guard (via core.sql_guard).
- Empty-result semantic self-healing with entity lookup (no negative caching).
- Exponential backoff + automatic model fallback on transient Groq errors.
- Real SQLite EXPLAIN QUERY PLAN grounding in analyze_query_performance().
"""

import os
import re
import json
import time
import tempfile
import pandas as pd
from dotenv import load_dotenv
from groq import Groq
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from models import MODELS
from evaluator import evaluate_one
from core.sql_guard import (
    open_readonly_connection,
    execute_readonly_sql,
    explain_query_plan,
)
from core.cache import QueryCache
from core.schema_context import build_enriched_schema, suggest_entity_matches
from core.semantic_layer import build_semantic_hint
from core.cost import extract_token_usage, estimate_cost_usd
from db_logs import get_verified_few_shots

# ---------- CONFIG ----------
load_dotenv()

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(_BASE_DIR, "ipl_2021_2024.db")
SCHEMA_PATH = os.path.join(_BASE_DIR, "schema.sql")
GOLDEN_PATH = os.path.join(_BASE_DIR, "golden_dataset.csv")
RESULTS_PATH = os.path.join(_BASE_DIR, "eval_results.csv")
MAX_HISTORY_MESSAGES = 6  # Last 3 user/assistant turns
# ----------------------------

_groq_client = None
_query_cache = None


def get_api_key() -> str | None:
    """Read GROQ_API_KEY dynamically from environment."""
    return os.getenv("GROQ_API_KEY")


def get_groq_client() -> Groq:
    """Lazy-initialize Groq client so importing main.py never crashes without a key."""
    global _groq_client
    api_key = get_api_key()
    if not api_key:
        raise ValueError("Missing GROQ_API_KEY. Please add it to your .env file.")
    if _groq_client is None:
        _groq_client = Groq(api_key=api_key)
    return _groq_client


def get_query_cache() -> QueryCache:
    """Lazy-initialize the thread-safe SQLite query cache."""
    global _query_cache
    if _query_cache is None:
        _query_cache = QueryCache()
    return _query_cache


def transcribe_audio(audio_bytes) -> str:
    """Transcribe audio bytes using Groq Whisper with guaranteed temp file cleanup."""
    if not audio_bytes:
        return ""

    tmp_file_path = None
    try:
        client = get_groq_client()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_file:
            tmp_file.write(audio_bytes)
            tmp_file_path = tmp_file.name

        with open(tmp_file_path, "rb") as f:
            transcription = client.audio.transcriptions.create(
                file=(tmp_file_path, f.read()),
                model="whisper-large-v3",
                response_format="json",
                language="en",
            )
        return transcription.text
    except Exception as e:
        print(f"Audio transcription error: {e}")
        return ""
    finally:
        if tmp_file_path and os.path.exists(tmp_file_path):
            try:
                os.remove(tmp_file_path)
            except OSError:
                pass


# ---------- helpers ----------
def load_schema(conn=None, enriched: bool = True) -> str:
    """Load schema.sql and optionally enrich it with FK hints, distinct values, and few-shot."""
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        base = f.read().strip()
    if not enriched:
        return base
    return build_enriched_schema(base, conn=conn)


def load_golden():
    return pd.read_csv(GOLDEN_PATH)


def make_llm(slug: str) -> ChatGroq:
    """Create a ChatGroq model for one Groq slug."""
    api_key = get_api_key()
    if not api_key:
        raise ValueError("Missing GROQ_API_KEY. Please add it to your .env file.")
    return ChatGroq(
        model_name=slug,
        groq_api_key=api_key,
        temperature=0,
        max_tokens=900,
    )


def _invoke_with_fallback(messages, llm, model_slug: str | None = None, max_attempts: int = 2):
    """
    Invoke LLM with exponential backoff and automatic fallback to another configured model.
    Returns (response, used_model_slug, llm_time_ms, input_tokens, output_tokens).
    """
    fallback_slugs = [slug for _, slug in MODELS if slug != model_slug]
    candidates = [(llm, model_slug or getattr(llm, "model_name", "primary"))]
    for fslug in fallback_slugs:
        candidates.append((None, fslug))

    last_err = None
    total_llm_ms = 0.0

    for cand_llm, cand_slug in candidates:
        active_llm = cand_llm
        for attempt in range(max_attempts):
            try:
                if active_llm is None:
                    active_llm = make_llm(cand_slug)
                t0 = time.perf_counter()
                resp = active_llm.invoke(messages)
                total_llm_ms += (time.perf_counter() - t0) * 1000.0
                inp_tok, out_tok = extract_token_usage(resp)
                return resp, cand_slug, total_llm_ms, inp_tok, out_tok
            except Exception as e:
                last_err = e
                wait_s = min(4.0, 0.5 * (2 ** attempt))
                if attempt + 1 < max_attempts:
                    time.sleep(wait_s)
                else:
                    print(f"[LLM fallback] Model {cand_slug} failed: {e}")

    raise last_err if last_err else RuntimeError("All LLM calls failed.")


def rewrite_followup_question(
    question: str,
    chat_history,
    llm,
    model_slug: str | None = None,
) -> tuple[str, float, int, int]:
    """
    Convert a multi-turn follow-up into a standalone question using a sliding window.
    Returns (standalone_question, llm_time_ms, input_tokens, output_tokens).
    """
    if not chat_history:
        return question, 0.0, 0, 0

    window = chat_history[-MAX_HISTORY_MESSAGES:]
    history_lines = []
    for m in window:
        role = "User" if isinstance(m, HumanMessage) else "Assistant"
        history_lines.append(f"{role}: {m.content}")
    history_text = "\n".join(history_lines)

    sys_msg = SystemMessage(content=(
        "Rewrite the user's latest question into a single clear standalone question using the "
        "conversation history if it contains references (like 'he', 'they', 'that team', '2024'). "
        "If the latest question is already standalone, return it unchanged. "
        "Return ONLY the rewritten question, nothing else."
    ))
    user_msg = HumanMessage(content=(
        f"Conversation history:\n{history_text}\n\n"
        f"Latest question: {question}\n\nStandalone question:"
    ))
    try:
        resp, _, llm_ms, inp, out = _invoke_with_fallback(
            [sys_msg, user_msg], llm, model_slug=model_slug, max_attempts=1
        )
        rewritten = (resp.content or "").strip().strip('"')
        return (rewritten if rewritten else question), llm_ms, inp, out
    except Exception:
        return question, 0.0, 0, 0


def clean_sql(raw: str) -> str:
    """Strip markdown fences / prose, return runnable SQL."""
    if not raw:
        return ""
    text = raw.strip()
    fence = re.search(r"```(?:sql)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    text = re.sub(r"^\s*sql\s*\n", "", text, flags=re.IGNORECASE)
    m = re.search(r"\b(SELECT|WITH)\b", text, re.IGNORECASE)
    if m:
        text = text[m.start():]
    return text.strip().strip("`").rstrip(";").strip("`").strip()


def parse_structured_sql_plan(raw: str) -> dict:
    """
    Parse structured JSON plan from LLM output with robust fallback to regex `clean_sql()`.
    Always returns:
      {sql, assumptions, chart_type, needs_clarification, clarification_question, confidence}
    """
    default_plan = {
        "sql": "",
        "assumptions": [],
        "chart_type": "auto",
        "needs_clarification": False,
        "clarification_question": None,
        "confidence": 0.75,
    }
    if not raw:
        return default_plan

    text = raw.strip()
    json_candidate = None
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        json_candidate = fence.group(1)
    else:
        brace = re.search(r"(\{.*\})", text, re.DOTALL)
        if brace:
            json_candidate = brace.group(1)

    if json_candidate:
        try:
            obj = json.loads(json_candidate)
            if isinstance(obj, dict):
                sql_raw = str(obj.get("sql") or "")
                conf = obj.get("confidence", 0.8)
                try:
                    conf_val = max(0.0, min(1.0, float(conf)))
                except (TypeError, ValueError):
                    conf_val = 0.8
                assumptions = obj.get("assumptions")
                if not isinstance(assumptions, list):
                    assumptions = []
                chart_type = str(obj.get("chart_type") or "auto").lower()
                if chart_type not in ("auto", "bar", "pie", "area", "kpi", "table"):
                    chart_type = "auto"
                return {
                    "sql": clean_sql(sql_raw) if sql_raw else "",
                    "assumptions": [str(a) for a in assumptions[:4]],
                    "chart_type": chart_type,
                    "needs_clarification": bool(obj.get("needs_clarification", False)),
                    "clarification_question": obj.get("clarification_question") or None,
                    "confidence": round(conf_val, 2),
                }
        except Exception:
            pass

    # Fallback: plain SQL or markdown-fenced SQL
    fallback_sql = clean_sql(text)
    default_plan["sql"] = fallback_sql
    default_plan["confidence"] = 0.7 if fallback_sql else 0.0
    return default_plan


def synthesize_answer(
    question: str,
    sql: str,
    df: pd.DataFrame,
    llm,
    model_slug: str | None = None,
) -> tuple[str, float, int, int]:
    """
    Generate a concise 1-2 sentence executive summary grounded strictly in returned rows.
    Returns (summary_text, llm_time_ms, input_tokens, output_tokens).
    """
    if df is None or len(df) == 0:
        return "", 0.0, 0, 0

    preview = df.head(15).to_dict(orient="records")
    sys_msg = SystemMessage(content=(
        "You are a concise cricket data analyst. Summarize the SQL query result in 1 to 2 crisp "
        "sentences that directly answer the user's question. "
        "Use ONLY numbers and names present in the provided rows. Never invent facts."
    ))
    user_msg = HumanMessage(content=(
        f"Question: {question}\n"
        f"Rows returned: {len(df)}\n"
        f"Data preview (up to 15 rows):\n{json.dumps(preview, default=str)}\n\nSummary:"
    ))
    try:
        resp, _, llm_ms, inp, out = _invoke_with_fallback(
            [sys_msg, user_msg], llm, model_slug=model_slug, max_attempts=1
        )
        return (resp.content or "").strip(), llm_ms, inp, out
    except Exception:
        return "", 0.0, 0, 0


def run_sql(conn, sql: str, max_rows: int | None = 100, timeout_s: float = 5.0):
    """Validate & execute read-only SQL with AST guard, timeout, and safe LIMIT."""
    return execute_readonly_sql(conn, sql, max_rows=max_rows, timeout_s=timeout_s)


def run_agent_query(
    question: str,
    schema: str,
    llm,
    conn,
    max_retries: int = 3,
    chat_history=None,
    use_cache: bool = True,
    max_rows: int | None = 100,
    model_slug: str | None = None,
    enable_summary: bool = True,
) -> dict:
    """
    Full v3 Text-to-SQL pipeline with structured output, semantic layer,
    grounded NL synthesis, token/cost tracking, and verified few-shot flywheel.
    """
    total_start = time.perf_counter()
    llm_time_ms = 0.0
    total_input_tokens = 0
    total_output_tokens = 0
    used_model = model_slug or getattr(llm, "model_name", "primary")
    cache = get_query_cache() if use_cache else None

    # 1. Rewrite multi-turn follow-up into standalone question
    effective_question = question
    if chat_history:
        effective_question, rw_ms, inp, out = rewrite_followup_question(
            question, chat_history, llm, model_slug=model_slug
        )
        llm_time_ms += rw_ms
        total_input_tokens += inp
        total_output_tokens += out

    # 2. Check guarded-similarity SQLite cache
    if cache is not None:
        cached_sql = cache.get(effective_question, schema)
        if cached_sql:
            df, err, db_ms = run_sql(conn, cached_sql, max_rows=max_rows)
            if err is None and df is not None and len(df) > 0:
                answer_summary = ""
                if enable_summary:
                    answer_summary, sum_ms, s_in, s_out = synthesize_answer(
                        effective_question, cached_sql, df, llm, model_slug=model_slug
                    )
                    llm_time_ms += sum_ms
                    total_input_tokens += s_in
                    total_output_tokens += s_out
                return {
                    "sql": cached_sql,
                    "df": df,
                    "retries": 0,
                    "db_time_ms": db_ms,
                    "llm_time_ms": llm_time_ms,
                    "total_time_ms": (time.perf_counter() - total_start) * 1000.0,
                    "error": None,
                    "is_cached": True,
                    "model_used": used_model,
                    "rewritten_question": effective_question,
                    "empty_retry_used": False,
                    "answer_summary": answer_summary,
                    "assumptions": ["Served from schema-hashed query cache"],
                    "confidence": 0.95,
                    "chart_type": "auto",
                    "needs_clarification": False,
                    "clarification_question": None,
                    "input_tokens": total_input_tokens,
                    "output_tokens": total_output_tokens,
                    "estimated_cost_usd": estimate_cost_usd(
                        used_model, total_input_tokens, total_output_tokens
                    ),
                }

    # 3. Dynamic Semantic Layer hints + Verified Few-Shot Flywheel
    semantic_hint = build_semantic_hint(effective_question)
    verified_shots = get_verified_few_shots(limit=3)
    flywheel_block = ""
    if verified_shots:
        shot_lines = [f"-- Q: {q}\n{s}" for q, s in verified_shots]
        flywheel_block = "\n\nVerified User-Approved Examples:\n" + "\n\n".join(shot_lines)

    semantic_block = f"\n\n{semantic_hint}" if semantic_hint else ""

    system_msg = SystemMessage(content=(
        "You are an expert SQLite text-to-SQL generator. Given a database schema, semantic metric "
        "definitions, and a question, respond with ONLY a valid JSON object matching this schema:\n"
        '{"sql": "<single read-only SELECT/WITH SQLite query>", '
        '"assumptions": ["<brief assumption>"], '
        '"chart_type": "auto|bar|pie|area|kpi|table", '
        '"needs_clarification": false, '
        '"clarification_question": null, '
        '"confidence": 0.9}\n'
        "Set needs_clarification=true ONLY if the question is genuinely ambiguous and cannot be "
        "reasonably answered. Never emit INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, or PRAGMA."
    ))

    messages = [system_msg]
    if chat_history and effective_question == question:
        messages.extend(chat_history[-MAX_HISTORY_MESSAGES:])
    messages.append(HumanMessage(content=(
        f"Schema:\n{schema}{semantic_block}{flywheel_block}\n\n"
        f"Question: {effective_question}\n\nJSON:"
    )))

    empty_retry_done = False
    last_plan = parse_structured_sql_plan("")
    last_err = None
    last_db_ms = 0.0

    for attempt in range(max_retries + 1):
        response, used_model, call_ms, inp, out = _invoke_with_fallback(
            messages, llm, model_slug=model_slug
        )
        llm_time_ms += call_ms
        total_input_tokens += inp
        total_output_tokens += out

        raw_content = response.content or ""
        plan = parse_structured_sql_plan(raw_content)
        last_plan = plan
        messages.append(AIMessage(content=raw_content))

        # Ambiguity guard: return clarifying question directly instead of guessing
        if plan["needs_clarification"] and plan["clarification_question"] and not plan["sql"]:
            return {
                "sql": "",
                "df": None,
                "retries": attempt,
                "db_time_ms": 0.0,
                "llm_time_ms": llm_time_ms,
                "total_time_ms": (time.perf_counter() - total_start) * 1000.0,
                "error": None,
                "is_cached": False,
                "model_used": used_model,
                "rewritten_question": effective_question,
                "empty_retry_used": False,
                "answer_summary": "",
                "assumptions": plan["assumptions"],
                "confidence": plan["confidence"],
                "chart_type": plan["chart_type"],
                "needs_clarification": True,
                "clarification_question": plan["clarification_question"],
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "estimated_cost_usd": estimate_cost_usd(
                    used_model, total_input_tokens, total_output_tokens
                ),
            }

        cleaned_sql = plan["sql"]
        if not cleaned_sql:
            last_err = "Could not extract SQL from response."
            messages.append(HumanMessage(
                content='Return a valid JSON object with a non-empty "sql" SELECT query.'
            ))
            continue

        df, err, db_ms = run_sql(conn, cleaned_sql, max_rows=max_rows)
        last_db_ms = db_ms

        if err is None and df is not None:
            # Semantic self-healing on empty results
            if len(df) == 0 and not empty_retry_done and attempt < max_retries:
                empty_retry_done = True
                hints = suggest_entity_matches(effective_question, conn)
                hint_block = (
                    f"\nPossible matching values in DB:\n{json.dumps(hints, indent=2)}"
                    if hints
                    else ""
                )
                messages.append(HumanMessage(content=(
                    "That query executed successfully but returned 0 rows. "
                    "Check player/team name spelling (names use initials like 'V Kohli'), "
                    "season format, or RCB team rename."
                    f"{hint_block}\nReturn the corrected JSON object."
                )))
                continue

            if cache is not None and len(df) > 0:
                cache.set(effective_question, schema, cleaned_sql)

            answer_summary = ""
            if enable_summary and len(df) > 0:
                answer_summary, sum_ms, s_in, s_out = synthesize_answer(
                    effective_question, cleaned_sql, df, llm, model_slug=used_model
                )
                llm_time_ms += sum_ms
                total_input_tokens += s_in
                total_output_tokens += s_out

            return {
                "sql": cleaned_sql,
                "df": df,
                "retries": attempt,
                "db_time_ms": db_ms,
                "llm_time_ms": llm_time_ms,
                "total_time_ms": (time.perf_counter() - total_start) * 1000.0,
                "error": None,
                "is_cached": False,
                "model_used": used_model,
                "rewritten_question": effective_question,
                "empty_retry_used": empty_retry_done,
                "answer_summary": answer_summary,
                "assumptions": plan["assumptions"],
                "confidence": plan["confidence"],
                "chart_type": plan["chart_type"],
                "needs_clarification": False,
                "clarification_question": None,
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "estimated_cost_usd": estimate_cost_usd(
                    used_model, total_input_tokens, total_output_tokens
                ),
            }

        last_err = err
        if attempt < max_retries:
            messages.append(HumanMessage(content=(
                f"Executing that SQL gave this error:\n{err}\n"
                "Fix the query and return the corrected JSON object."
            )))
            print(f"      [Retry {attempt+1}/{max_retries}] Fixing error: {str(err).splitlines()[-1][:60]}...")

    return {
        "sql": last_plan["sql"],
        "df": None,
        "retries": max_retries,
        "db_time_ms": last_db_ms,
        "llm_time_ms": llm_time_ms,
        "total_time_ms": (time.perf_counter() - total_start) * 1000.0,
        "error": last_err or "max_retries_exceeded",
        "is_cached": False,
        "model_used": used_model,
        "rewritten_question": effective_question,
        "empty_retry_used": empty_retry_done,
        "answer_summary": "",
        "assumptions": last_plan["assumptions"],
        "confidence": last_plan["confidence"],
        "chart_type": last_plan["chart_type"],
        "needs_clarification": False,
        "clarification_question": None,
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "estimated_cost_usd": estimate_cost_usd(
            used_model, total_input_tokens, total_output_tokens
        ),
    }


def generate_and_heal_sql(
    question: str,
    schema: str,
    llm,
    conn,
    max_retries: int = 3,
    chat_history=None,
    use_cache: bool = True,
    max_rows: int | None = 100,
):
    """Backward-compatible wrapper returning 6-tuple."""
    res = run_agent_query(
        question=question,
        schema=schema,
        llm=llm,
        conn=conn,
        max_retries=max_retries,
        chat_history=chat_history,
        use_cache=use_cache,
        max_rows=max_rows,
        enable_summary=False,
    )
    return (
        res["sql"],
        res["df"],
        res["retries"],
        res["db_time_ms"],
        res["error"],
        res["is_cached"],
    )


def analyze_query_performance(sql: str, schema: str, llm, conn=None) -> str:
    """Acts as a Senior DBA grounded in the REAL SQLite EXPLAIN QUERY PLAN output."""
    plan_text = "Not available (no DB connection passed)."
    if conn is not None:
        plan_text = explain_query_plan(conn, sql)

    sys_msg = SystemMessage(content=(
        "You are a Senior Database Administrator and Data Engineer. "
        "Analyze the provided SQLite query, schema, and REAL EXPLAIN QUERY PLAN output for bottlenecks. "
        "Ground your critique in the execution plan (e.g. SCAN vs SEARCH USING INDEX). "
        "Return a concise Markdown response with three sections:\n"
        "1. **Optimization Score**: Score out of 100.\n"
        "2. **Execution Plan & Bottlenecks**: Cite what the real EXPLAIN QUERY PLAN shows.\n"
        "3. **Recommendations**: Specific indexes or query rewrites."
    ))
    messages = [
        sys_msg,
        HumanMessage(content=(
            f"Schema:\n{schema}\n\nQuery:\n{sql}\n\n"
            f"EXPLAIN QUERY PLAN:\n{plan_text}\n\nAnalysis:"
        )),
    ]
    response, _, _, _, _ = _invoke_with_fallback(messages, llm)
    return f"```text\nEXPLAIN QUERY PLAN:\n{plan_text}\n```\n\n{response.content}"


def gold_result_to_df(gold_result_json: str) -> pd.DataFrame:
    """Rebuild the gold result DataFrame from stored JSON."""
    obj = json.loads(gold_result_json)
    return pd.DataFrame(obj["rows"], columns=obj["columns"])


# ---------- the main eval flow ----------
def run_eval():
    conn = open_readonly_connection(DB_PATH)
    schema = load_schema(conn=conn, enriched=True)
    golden = load_golden()

    all_rows = []
    scoreboard = {}

    for name, slug in MODELS:
        print(f"\n{'='*60}\nMODEL: {name}  ({slug})\n{'='*60}")
        llm = make_llm(slug)
        correct = 0
        pass_at_1 = 0

        for _, g in golden.iterrows():
            qid = g["id"]
            question = g["question"]
            order_sensitive = str(g["order_sensitive"]).upper() == "TRUE"
            gold_df = gold_result_to_df(g["gold_result_json"])

            try:
                gold_sql = g["gold_sql"]
                _, _, gold_time_ms = run_sql(conn, gold_sql, max_rows=None)

                res = run_agent_query(
                    question,
                    schema,
                    llm,
                    conn,
                    use_cache=False,
                    max_rows=None,
                    model_slug=slug,
                    enable_summary=False,
                )
                sql = res["sql"]
                gen_df = res["df"]
                retries = res["retries"]
                gen_time_ms = res["db_time_ms"]
                gen_err = res["error"]
                llm_time_ms = res["llm_time_ms"]
            except Exception as e:
                print(f"  #{qid:2} [{g['difficulty']:6}] GEN-ERROR: {e}")
                all_rows.append(dict(
                    model=name, id=qid, difficulty=g["difficulty"],
                    correct=False, reason="gen_error", sql="",
                    retries=0, gen_time_ms=0.0, gold_time_ms=0.0, llm_time_ms=0.0,
                ))
                continue

            if gen_df is None:
                verdict = {"correct": False, "reason": f"sql_error: {gen_err}"}
            else:
                verdict = evaluate_one(gold_df, gen_df, order_sensitive, gold_time_ms, gen_time_ms)

            if verdict["correct"]:
                correct += 1
                if retries == 0:
                    pass_at_1 += 1

            mark = "OK " if verdict["correct"] else "XX "
            print(f"  #{qid:2} [{g['difficulty']:6}] {mark} {verdict['reason']} (Retries: {retries})")
            all_rows.append(dict(
                model=name, id=qid, difficulty=g["difficulty"],
                correct=verdict["correct"], reason=verdict["reason"],
                sql=sql, retries=retries,
                gen_time_ms=gen_time_ms, gold_time_ms=gold_time_ms, llm_time_ms=llm_time_ms,
            ))

        total = len(golden)
        scoreboard[name] = (correct, pass_at_1)
        print(f"\n  PASS@1: {pass_at_1}/{total} = {100*pass_at_1/total:.1f}% | FINAL (Self-Healed): {correct}/{total} = {100*correct/total:.1f}%")

    conn.close()

    print(f"\n{'='*60}\nFINAL SCOREBOARD (execution accuracy)\n{'='*60}")
    total = len(golden)
    for name, _ in MODELS:
        c, p1 = scoreboard[name]
        print(f"  {name:18s} pass@1={p1:2}/{total} ({100*p1/total:5.1f}%) | final={c:2}/{total} ({100*c/total:5.1f}%)")

    pd.DataFrame(all_rows).to_csv(RESULTS_PATH, index=False)
    print(f"\nDetailed results saved -> {RESULTS_PATH}")


if __name__ == "__main__":
    if not get_api_key():
        print("Missing GROQ_API_KEY - add it to your .env file")
    else:
        run_eval()

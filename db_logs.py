import os
import sqlite3
import datetime

LOG_DB_PATH = "/tmp/chat_logs.db" if os.getenv("VERCEL") else "chat_logs.db"

_EXTRA_COLUMNS = {
    "model_slug": "TEXT",
    "llm_time_ms": "REAL",
    "db_time_ms": "REAL",
    "retries": "INTEGER",
    "is_cached": "INTEGER",
    "input_tokens": "INTEGER",
    "output_tokens": "INTEGER",
    "estimated_cost_usd": "REAL",
    "confidence": "REAL",
    "feedback": "INTEGER",
    "question_text": "TEXT",
}


def init_log_db(db_path: str = LOG_DB_PATH):
    """Initialize chat_logs.db and safely migrate observability + feedback columns."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                sql_generated TEXT,
                insights TEXT,
                model_slug TEXT,
                llm_time_ms REAL,
                db_time_ms REAL,
                retries INTEGER,
                is_cached INTEGER,
                input_tokens INTEGER,
                output_tokens INTEGER,
                estimated_cost_usd REAL,
                confidence REAL,
                feedback INTEGER,
                question_text TEXT
            )
        """)
        existing_cols = {
            row[1] for row in cursor.execute("PRAGMA table_info(conversations)").fetchall()
        }
        for col, col_type in _EXTRA_COLUMNS.items():
            if col not in existing_cols:
                cursor.execute(f"ALTER TABLE conversations ADD COLUMN {col} {col_type}")
        conn.commit()
    finally:
        conn.close()


def log_chat(
    session_id,
    role,
    message,
    sql_generated=None,
    insights=None,
    model_slug=None,
    llm_time_ms=None,
    db_time_ms=None,
    retries=None,
    is_cached=None,
    input_tokens=None,
    output_tokens=None,
    estimated_cost_usd=None,
    confidence=None,
    question_text=None,
    db_path: str = LOG_DB_PATH,
) -> int | None:
    """Insert a chat log entry with observability metrics and return its row ID."""
    conn = None
    try:
        init_log_db(db_path)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        cursor = conn.cursor()

        if not isinstance(message, str):
            message = str(message)

        cached_int = None if is_cached is None else int(bool(is_cached))
        cursor.execute(
            """
            INSERT INTO conversations (
                session_id, timestamp, role, message, sql_generated, insights,
                model_slug, llm_time_ms, db_time_ms, retries, is_cached,
                input_tokens, output_tokens, estimated_cost_usd, confidence, question_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                datetime.datetime.now().isoformat(),
                role,
                message,
                sql_generated,
                insights,
                model_slug,
                llm_time_ms,
                db_time_ms,
                retries,
                cached_int,
                input_tokens,
                output_tokens,
                estimated_cost_usd,
                confidence,
                question_text,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid) if cursor.lastrowid else None
    except Exception as e:
        print(f"Failed to log chat: {e}")
        return None
    finally:
        if conn is not None:
            conn.close()


def record_feedback(log_id: int, rating: int, db_path: str = LOG_DB_PATH) -> bool:
    """Save thumbs-up (+1) or thumbs-down (-1) feedback for a logged assistant query."""
    if rating not in (1, -1):
        return False
    conn = None
    try:
        init_log_db(db_path)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        cur = conn.execute(
            "UPDATE conversations SET feedback = ? WHERE id = ?",
            (rating, int(log_id)),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception as e:
        print(f"Failed to record feedback: {e}")
        return False
    finally:
        if conn is not None:
            conn.close()


def get_verified_few_shots(limit: int = 3, db_path: str = LOG_DB_PATH) -> list[tuple[str, str]]:
    """Return recent user-upvoted (question, sql) pairs for the few-shot flywheel."""
    conn = None
    try:
        init_log_db(db_path)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        rows = conn.execute(
            """
            SELECT DISTINCT question_text, sql_generated
            FROM conversations
            WHERE role = 'assistant'
              AND feedback = 1
              AND question_text IS NOT NULL
              AND sql_generated IS NOT NULL
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [(q, s) for q, s in rows if q and s]
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def get_observability_summary(db_path: str = LOG_DB_PATH) -> dict:
    """Aggregate latency, cache, token, cost, confidence, and feedback metrics."""
    try:
        init_log_db(db_path)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        try:
            row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM(CASE WHEN is_cached = 1 THEN 1 ELSE 0 END), 0),
                    COALESCE(AVG(llm_time_ms), 0.0),
                    COALESCE(AVG(db_time_ms), 0.0),
                    COALESCE(AVG(retries), 0.0),
                    COALESCE(SUM(input_tokens), 0),
                    COALESCE(SUM(output_tokens), 0),
                    COALESCE(SUM(estimated_cost_usd), 0.0),
                    COALESCE(AVG(confidence), 0.0),
                    COALESCE(SUM(CASE WHEN feedback = 1 THEN 1 ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN feedback = -1 THEN 1 ELSE 0 END), 0)
                FROM conversations
                WHERE role = 'assistant' AND sql_generated IS NOT NULL
                """
            ).fetchone()
            total = int(row[0])
            cached = int(row[1])
            return {
                "total_queries": total,
                "cache_hits": cached,
                "cache_hit_rate": (100.0 * cached / total) if total else 0.0,
                "avg_llm_ms": float(row[2]),
                "avg_db_ms": float(row[3]),
                "avg_retries": float(row[4]),
                "total_input_tokens": int(row[5]),
                "total_output_tokens": int(row[6]),
                "total_tokens": int(row[5]) + int(row[6]),
                "total_cost_usd": round(float(row[7]), 6),
                "avg_confidence": round(float(row[8]), 2),
                "positive_feedback": int(row[9]),
                "negative_feedback": int(row[10]),
            }
        finally:
            conn.close()
    except Exception:
        return {
            "total_queries": 0,
            "cache_hits": 0,
            "cache_hit_rate": 0.0,
            "avg_llm_ms": 0.0,
            "avg_db_ms": 0.0,
            "avg_retries": 0.0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_tokens": 0,
            "total_cost_usd": 0.0,
            "avg_confidence": 0.0,
            "positive_feedback": 0,
            "negative_feedback": 0,
        }

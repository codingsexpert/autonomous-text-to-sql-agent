"""
core/cache.py - Thread-safe SQLite query cache with schema-hash invalidation
and guarded token-similarity matching for close paraphrases.

Why guarded similarity:
- Exact-match misses on harmless wording changes ('Top 5 scorers 2024' vs '2024 top 5 scorers').
- Guards all numeric tokens (years/limits like '2023' vs '2024', '5' vs '10') so a
  paraphrase hit can NEVER return SQL for the wrong year or limit!
"""

import hashlib
import os
import re
import sqlite3
import datetime
from threading import Lock

CACHE_DB_PATH = "/tmp/query_cache.db" if os.getenv("VERCEL") else "query_cache.db"
_init_lock = Lock()
_initialized_paths: set[str] = set()

_FILLER_WORDS = frozenset({
    "the", "a", "an", "in", "of", "for", "me", "give", "show", "list", "please",
    "tell", "what", "who", "are", "is", "was", "were", "ipl", "all", "can", "you",
    "find", "get", "to", "by", "from", "with", "ke", "ka", "ki", "ko", "mein",
})


def schema_fingerprint(schema_text: str) -> str:
    """Return a short deterministic hash of the schema text."""
    return hashlib.sha256((schema_text or "").encode("utf-8")).hexdigest()[:16]


def _normalize_question(question: str) -> str:
    return " ".join((question or "").strip().lower().split())


def _content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if w not in _FILLER_WORDS}


def _numeric_tokens(text: str) -> set[str]:
    return set(re.findall(r"\d+", text or ""))


class QueryCache:
    """SQLite-backed exact + guarded-similarity cache scoped by schema fingerprint."""

    def __init__(self, db_path: str = CACHE_DB_PATH):
        self.db_path = db_path
        self._ensure_init()

    def _ensure_init(self):
        with _init_lock:
            if self.db_path in _initialized_paths:
                return
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            try:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sql_cache (
                        question_key TEXT NOT NULL,
                        schema_hash TEXT NOT NULL,
                        sql_query TEXT NOT NULL,
                        hit_count INTEGER DEFAULT 0,
                        created_at TEXT NOT NULL,
                        last_used_at TEXT NOT NULL,
                        PRIMARY KEY (question_key, schema_hash)
                    )
                """)
                conn.commit()
                _initialized_paths.add(self.db_path)
            finally:
                conn.close()

    def get(self, question: str, schema_text: str, similarity_threshold: float = 0.85) -> str | None:
        key = _normalize_question(question)
        shash = schema_fingerprint(schema_text)
        if not key:
            return None
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            # 1. Exact match first
            row = conn.execute(
                "SELECT sql_query FROM sql_cache WHERE question_key = ? AND schema_hash = ?",
                (key, shash),
            ).fetchone()
            matched_key = key if row is not None else None
            matched_sql = row[0] if row is not None else None

            # 2. Guarded token-similarity fallback (same numeric tokens required!)
            if matched_sql is None and similarity_threshold < 1.0:
                q_tokens = _content_tokens(key)
                q_nums = _numeric_tokens(key)
                if len(q_tokens) >= 2:
                    candidates = conn.execute(
                        "SELECT question_key, sql_query FROM sql_cache WHERE schema_hash = ?",
                        (shash,),
                    ).fetchall()
                    best_score = 0.0
                    for cand_key, cand_sql in candidates:
                        if _numeric_tokens(cand_key) != q_nums:
                            continue
                        c_tokens = _content_tokens(cand_key)
                        if not c_tokens:
                            continue
                        union = len(q_tokens | c_tokens)
                        score = len(q_tokens & c_tokens) / union if union else 0.0
                        if score >= similarity_threshold and score > best_score:
                            best_score = score
                            matched_key = cand_key
                            matched_sql = cand_sql

            if matched_sql is None or matched_key is None:
                return None

            now = datetime.datetime.now().isoformat()
            conn.execute(
                "UPDATE sql_cache SET hit_count = hit_count + 1, last_used_at = ? "
                "WHERE question_key = ? AND schema_hash = ?",
                (now, matched_key, shash),
            )
            conn.commit()
            return matched_sql
        finally:
            conn.close()

    def set(self, question: str, schema_text: str, sql_query: str) -> None:
        key = _normalize_question(question)
        shash = schema_fingerprint(schema_text)
        if not key or not sql_query:
            return
        now = datetime.datetime.now().isoformat()
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            conn.execute(
                """
                INSERT INTO sql_cache (question_key, schema_hash, sql_query, hit_count, created_at, last_used_at)
                VALUES (?, ?, ?, 0, ?, ?)
                ON CONFLICT(question_key, schema_hash) DO UPDATE SET
                    sql_query = excluded.sql_query,
                    last_used_at = excluded.last_used_at
                """,
                (key, shash, sql_query, now, now),
            )
            conn.commit()
        finally:
            conn.close()

    def stats(self) -> dict:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(hit_count), 0) FROM sql_cache"
            ).fetchone()
            return {"entries": int(row[0]), "total_hits": int(row[1])}
        finally:
            conn.close()

    def clear(self) -> None:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            conn.execute("DELETE FROM sql_cache")
            conn.commit()
        finally:
            conn.close()

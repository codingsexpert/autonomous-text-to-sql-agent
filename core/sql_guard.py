"""
core/sql_guard.py - Strict read-only SQLite execution & AST-level SQL validation.

Protections:
- Opens SQLite in URI read-only mode (`mode=ro`) + `PRAGMA query_only = ON`.
- Parses SQL using `sqlparse` to allow strictly ONE `SELECT` or `WITH` statement.
- Blocks DDL/DML/admin tokens outside string literals and comments
  (INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, REPLACE, CREATE, ATTACH, DETACH,
   PRAGMA, VACUUM, REINDEX, ANALYZE).
- Enforces query execution timeout via SQLite `set_progress_handler`.
- Safely applies an outer `LIMIT` wrapper (skippable during evaluation).
"""

import os
import sqlite3
import time
import pandas as pd
import sqlparse
from sqlparse import tokens as T

FORBIDDEN_KEYWORDS = frozenset({
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "TRUNCATE",
    "REPLACE",
    "CREATE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "REINDEX",
    "ANALYZE",
})

ALLOWED_STATEMENT_TYPES = frozenset({"SELECT", "UNKNOWN"})


def open_readonly_connection(db_path: str) -> sqlite3.Connection:
    """Open a SQLite database in strict read-only mode."""
    abs_path = os.path.abspath(db_path)
    uri = f"file:{abs_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    return conn


def _iter_non_literal_tokens(statement):
    """Yield uppercase keyword/DDL/DML tokens, ignoring strings and comments."""
    for tok in statement.flatten():
        if tok.ttype in (T.Literal.String.Single, T.Literal.String.Symbol, T.Comment.Single, T.Comment.Multiline):
            continue
        if tok.ttype in (T.Keyword, T.Keyword.DML, T.Keyword.DDL, T.Keyword.CTE):
            yield tok.value.strip().upper()


def validate_sql(sql: str) -> tuple[bool, str | None, str]:
    """
    Validate that `sql` is a single read-only SELECT/WITH query.
    Returns (is_valid, error_message, normalized_sql).
    """
    if not sql or not sql.strip():
        return False, "Security Error: Empty SQL query.", ""

    cleaned = sql.strip().rstrip(";").strip()
    statements = [s for s in sqlparse.parse(cleaned) if str(s).strip() and s.get_type() != "UNKNOWN" or str(s).strip()]

    # Filter out pure whitespace/comment statements
    non_empty = []
    for stmt in statements:
        has_code = any(
            tok.ttype not in (T.Whitespace, T.Newline, T.Comment.Single, T.Comment.Multiline)
            and tok.value.strip() not in ("", ";")
            for tok in stmt.flatten()
        )
        if has_code:
            non_empty.append(stmt)

    if len(non_empty) == 0:
        return False, "Security Error: Empty SQL query.", ""
    if len(non_empty) > 1:
        return False, "Security Error: Multiple SQL statements are not permitted.", ""

    stmt = non_empty[0]

    # Check the very first meaningful token is SELECT or WITH
    first_kw = None
    for tok in stmt.flatten():
        if tok.ttype in (T.Whitespace, T.Newline, T.Comment.Single, T.Comment.Multiline):
            continue
        first_kw = tok.value.strip().upper()
        break

    if first_kw not in ("SELECT", "WITH"):
        return (
            False,
            f"Security Error: Only read-only SELECT/WITH queries are permitted (got '{first_kw}').",
            "",
        )

    for kw in _iter_non_literal_tokens(stmt):
        if kw in FORBIDDEN_KEYWORDS:
            return (
                False,
                f"Security Error: Forbidden SQL keyword '{kw}' detected. Only READ (SELECT) queries are permitted.",
                "",
            )

    return True, None, cleaned


def apply_safe_limit(sql: str, max_rows: int = 100) -> str:
    """
    Wrap query with a safe outer LIMIT without breaking subqueries/comments/trailing semicolons.
    Uses a subquery wrapper if no top-level LIMIT clause exists.
    """
    cleaned = sql.strip().rstrip(";").strip()
    statements = sqlparse.parse(cleaned)
    if not statements:
        return cleaned

    # Check only top-level tokens of the statement for a LIMIT keyword
    has_top_level_limit = any(
        tok.ttype in (T.Keyword, T.Keyword.DML) and tok.value.strip().upper() == "LIMIT"
        for tok in statements[0].tokens
    )
    if has_top_level_limit:
        return cleaned
    return f"SELECT * FROM ({cleaned}) AS _limited_q LIMIT {int(max_rows)}"


def execute_readonly_sql(
    conn: sqlite3.Connection,
    sql: str,
    max_rows: int | None = 100,
    timeout_s: float = 5.0,
) -> tuple[pd.DataFrame | None, str | None, float]:
    """
    Validate and safely execute SQL with a timeout.
    Returns (DataFrame | None, error_str | None, exec_time_ms).
    """
    start = time.perf_counter()
    is_valid, err, normalized = validate_sql(sql)
    if not is_valid:
        t_ms = (time.perf_counter() - start) * 1000.0
        return None, err, t_ms

    exec_sql = apply_safe_limit(normalized, max_rows=max_rows) if max_rows is not None else normalized

    deadline = time.monotonic() + timeout_s

    def _timeout_handler():
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_timeout_handler, 10000)
    try:
        df = pd.read_sql_query(exec_sql, conn)
        t_ms = (time.perf_counter() - start) * 1000.0
        return df, None, t_ms
    except sqlite3.OperationalError as e:
        t_ms = (time.perf_counter() - start) * 1000.0
        if "interrupted" in str(e).lower():
            return None, f"Query Timeout: Execution exceeded {timeout_s:.1f}s limit.", t_ms
        return None, str(e), t_ms
    except Exception as e:
        t_ms = (time.perf_counter() - start) * 1000.0
        return None, str(e), t_ms
    finally:
        conn.set_progress_handler(None, 0)


def explain_query_plan(conn: sqlite3.Connection, sql: str) -> str:
    """Return the real SQLite EXPLAIN QUERY PLAN output for a validated SELECT query."""
    is_valid, err, normalized = validate_sql(sql)
    if not is_valid:
        return f"Unable to explain query: {err}"
    try:
        cur = conn.cursor()
        rows = cur.execute(f"EXPLAIN QUERY PLAN {normalized}").fetchall()
        if not rows:
            return "No execution plan returned."
        lines = [" | ".join(str(x) for x in row) for row in rows]
        return "\n".join(lines)
    except Exception as e:
        return f"EXPLAIN QUERY PLAN failed: {e}"

"""
core/db_manager.py - Manages default IPL DB + user-uploaded CSV datasets in isolated SQLite DBs.

Safety:
- Uploaded CSVs are stored under `uploads/` as separate SQLite `.db` files.
- The built-in `ipl_2021_2024.db` is never modified or deleted.
- Table and column names are strictly sanitized to `[a-z0-9_]`.
- Every query execution still opens the target DB in strict read-only URI mode (`mode=ro`).
"""

import io
import os
import re
import sqlite3
import uuid
import pandas as pd

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOADS_DIR = "/tmp/uploads" if os.getenv("VERCEL") else os.path.join(_ROOT_DIR, "uploads")
DEFAULT_DB_ID = "ipl"
DEFAULT_DB_PATH = os.path.join(_ROOT_DIR, "ipl_2021_2024.db")


def _sanitize_identifier(name: str, fallback: str = "col") -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", (name or "").strip().lower()).strip("_")
    if not s or s[0].isdigit():
        s = f"{fallback}_{s}" if s else fallback
    return s[:64]


def _ensure_uploads_dir():
    os.makedirs(UPLOADS_DIR, exist_ok=True)


def list_databases() -> list[dict]:
    """List built-in IPL database plus any uploaded CSV SQLite databases."""
    dbs = [
        {
            "id": DEFAULT_DB_ID,
            "name": "IPL 2021–2024 (Default)",
            "is_default": True,
        }
    ]
    if os.path.isdir(UPLOADS_DIR):
        for fname in sorted(os.listdir(UPLOADS_DIR)):
            if fname.endswith(".db"):
                db_id = fname[:-3]
                label = db_id.split("__", 1)[1].replace("_", " ") if "__" in db_id else db_id
                dbs.append({
                    "id": db_id,
                    "name": f"{label} (CSV)",
                    "is_default": False,
                })
    return dbs


def resolve_db_path(db_id: str | None) -> str:
    """Resolve a db_id safely to an existing local SQLite path (prevents path traversal)."""
    if not db_id or db_id == DEFAULT_DB_ID:
        return DEFAULT_DB_PATH
    if "/" in db_id or "\\" in db_id or ".." in db_id:
        raise ValueError("Invalid database ID.")
    path = os.path.join(UPLOADS_DIR, f"{db_id}.db")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Database '{db_id}' not found.")
    return path


def import_csv_to_sqlite(filename: str, content_bytes: bytes, max_rows: int = 50000) -> dict:
    """Convert uploaded CSV bytes into a standalone SQLite DB under `uploads/`."""
    _ensure_uploads_dir()
    base_name = os.path.splitext(os.path.basename(filename or "dataset.csv"))[0]
    clean_table = _sanitize_identifier(base_name, fallback="dataset")
    short_id = uuid.uuid4().hex[:6]
    db_id = f"{short_id}__{clean_table}"
    db_path = os.path.join(UPLOADS_DIR, f"{db_id}.db")

    df = pd.read_csv(io.BytesIO(content_bytes))
    if len(df) > max_rows:
        df = df.head(max_rows)

    # Sanitize column names uniquely
    seen: dict[str, int] = {}
    new_cols = []
    for idx, col in enumerate(df.columns):
        base_col = _sanitize_identifier(str(col), fallback=f"col_{idx}")
        count = seen.get(base_col, 0)
        seen[base_col] = count + 1
        new_cols.append(base_col if count == 0 else f"{base_col}_{count}")
    df.columns = new_cols

    conn = sqlite3.connect(db_path)
    try:
        df.to_sql(clean_table, conn, if_exists="replace", index=False)
        conn.commit()
    finally:
        conn.close()

    return {
        "id": db_id,
        "name": f"{clean_table.replace('_', ' ')} (CSV)",
        "table": clean_table,
        "row_count": int(len(df)),
        "columns": new_cols,
        "is_default": False,
    }


def inspect_schema(conn: sqlite3.Connection, sample_rows: int = 3) -> dict:
    """Return structured schema metadata (tables, columns, row counts, sample rows, DDL)."""
    cur = conn.cursor()
    tables_info = []
    ddl_parts = []

    table_names = [
        r[0]
        for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]

    for t in table_names:
        ddl_row = cur.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)
        ).fetchone()
        if ddl_row and ddl_row[0]:
            ddl_parts.append(ddl_row[0].strip() + ";")

        cols = [
            {"name": row[1], "type": row[2] or "TEXT"}
            for row in cur.execute(f'PRAGMA table_info("{t}")').fetchall()
        ]
        row_count = int(cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])

        df = pd.read_sql_query(f'SELECT * FROM "{t}" LIMIT {int(sample_rows)}', conn)
        samples = df.where(pd.notna(df), None).to_dict(orient="records")

        tables_info.append({
            "name": t,
            "row_count": row_count,
            "columns": cols,
            "samples": samples,
        })

    return {
        "tables": tables_info,
        "ddl": "\n\n".join(ddl_parts),
    }

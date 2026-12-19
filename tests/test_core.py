"""Unit tests for core security, caching, schema grounding, charts, and evaluator."""

import os
import pandas as pd
import pytest

from core.sql_guard import (
    validate_sql,
    apply_safe_limit,
    open_readonly_connection,
    execute_readonly_sql,
    explain_query_plan,
)
from core.cache import QueryCache
from core.schema_context import build_enriched_schema, suggest_entity_matches
from core.charts import coerce_numeric_columns, build_auto_chart
from evaluator import compare_dataframes, evaluate_one

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ipl_2021_2024.db")


# ---------- SQL Guard Tests ----------
def test_validate_sql_allows_select_and_with():
    ok, err, norm = validate_sql("SELECT * FROM matches LIMIT 5;")
    assert ok and err is None and norm == "SELECT * FROM matches LIMIT 5"

    ok2, err2, _ = validate_sql("WITH top AS (SELECT batter FROM deliveries LIMIT 5) SELECT * FROM top")
    assert ok2 and err2 is None


def test_validate_sql_blocks_injection_and_mutations():
    dangerous = [
        "DELETE FROM matches",
        "DELETE\nFROM matches",
        "SELECT * FROM matches; DROP TABLE matches",
        "PRAGMA table_info(matches)",
        "ATTACH DATABASE 'x.db' AS x",
        "UPDATE matches SET winner = 'A'",
        "INSERT INTO matches (id) VALUES (1)",
        "VACUUM",
        "",
        "   -- just a comment",
    ]
    for q in dangerous:
        ok, err, _ = validate_sql(q)
        assert not ok, f"Should have blocked: {q!r}"
        assert err is not None


def test_validate_sql_allows_keywords_inside_string_literals():
    ok, err, _ = validate_sql("SELECT * FROM matches WHERE venue LIKE '%create %' OR city = 'delete'")
    assert ok and err is None


def test_apply_safe_limit():
    q = apply_safe_limit("SELECT * FROM matches", max_rows=50)
    assert "LIMIT 50" in q
    q_existing = apply_safe_limit("SELECT * FROM matches LIMIT 5", max_rows=50)
    assert q_existing == "SELECT * FROM matches LIMIT 5"


def test_readonly_connection_and_explain_plan():
    if not os.path.exists(DB_PATH):
        pytest.skip("ipl_2021_2024.db not present")
    conn = open_readonly_connection(DB_PATH)
    try:
        df, err, ms = execute_readonly_sql(conn, "SELECT COUNT(*) AS cnt FROM matches", max_rows=10)
        assert err is None and df is not None and df.iloc[0]["cnt"] > 0 and ms >= 0

        plan = explain_query_plan(conn, "SELECT * FROM deliveries d JOIN matches m ON d.match_id = m.id LIMIT 5")
        assert "matches" in plan.lower() or "deliveries" in plan.lower()
    finally:
        conn.close()


# ---------- Query Cache Tests ----------
def test_query_cache_schema_invalidation(tmp_path):
    cache_file = str(tmp_path / "test_cache.db")
    cache = QueryCache(db_path=cache_file)

    schema_v1 = "CREATE TABLE t1 (id INT);"
    schema_v2 = "CREATE TABLE t1 (id INT, name TEXT);"

    cache.set("  Top   Scorers?  ", schema_v1, "SELECT 1")
    assert cache.get("top scorers?", schema_v1) == "SELECT 1"
    # Different schema hash should miss
    assert cache.get("top scorers?", schema_v2) is None
    assert cache.stats()["total_hits"] == 1

    cache.clear()
    assert cache.stats()["entries"] == 0


# ---------- Schema Context Tests ----------
def test_enriched_schema_and_entity_lookup():
    if not os.path.exists(DB_PATH):
        pytest.skip("ipl_2021_2024.db not present")
    conn = open_readonly_connection(DB_PATH)
    try:
        enriched = build_enriched_schema("CREATE TABLE matches (id INT);", conn=conn)
        assert "Royal Challengers Bengaluru" in enriched
        assert "Royal Challengers Bangalore" in enriched
        assert "deliveries.match_id" in enriched

        hints = suggest_entity_matches("How many runs did Kohli score?", conn)
        assert any("Kohli" in v for v in hints.get("matching_batters", []))
    finally:
        conn.close()


# ---------- Charts Tests ----------
def test_charts_handle_numeric_strings():
    df = pd.DataFrame({"team": ["CSK", "MI", "RCB"], "wins": ["10", "8", "7"]})
    coerced = coerce_numeric_columns(df)
    assert pd.api.types.is_numeric_dtype(coerced["wins"])
    fig = build_auto_chart(df)
    assert fig is not None


# ---------- Evaluator Tests ----------
def test_evaluator_flexible_column_and_numeric_equality():
    gold = pd.DataFrame({"batter": ["V Kohli"], "runs": [100]})
    gen = pd.DataFrame({"name": ["V Kohli"], "total": [100.0]})
    assert compare_dataframes(gold, gen)
    verdict = evaluate_one(gold, gen)
    assert verdict["correct"] is True

    gold_single = pd.DataFrame({"batter": ["V Kohli"]})
    assert compare_dataframes(gold_single, gen)


# ---------- v3 AI Engineering Tests ----------
def test_semantic_layer_linking():
    from core.semantic_layer import build_semantic_hint

    hint = build_semantic_hint("What is RCB's strike rate and total sixes in 2024?")
    assert "strike_rate" in hint
    assert "boundaries" in hint
    assert "Royal Challengers Bengaluru" in hint
    assert "Royal Challengers Bangalore" in hint


def test_guarded_similarity_cache_blocks_wrong_year(tmp_path):
    cache = QueryCache(db_path=str(tmp_path / "sim_cache.db"))
    schema = "CREATE TABLE matches (id INT);"

    cache.set("Top 5 run scorers in 2024", schema, "SELECT 2024")
    # Paraphrase with same numeric tokens should HIT
    assert cache.get("2024 top 5 run scorers", schema) == "SELECT 2024"
    # Same wording with DIFFERENT year MUST miss!
    assert cache.get("Top 5 run scorers in 2023", schema) is None


def test_structured_sql_plan_parser_and_fallback():
    from main import parse_structured_sql_plan

    json_resp = '''```json
    {"sql": "SELECT COUNT(*) FROM matches;", "assumptions": ["All seasons"], "chart_type": "kpi", "needs_clarification": false, "clarification_question": null, "confidence": 0.93}
    ```'''
    plan = parse_structured_sql_plan(json_resp)
    assert plan["sql"] == "SELECT COUNT(*) FROM matches"
    assert plan["confidence"] == 0.93
    assert plan["chart_type"] == "kpi"
    assert plan["assumptions"] == ["All seasons"]

    # Plain SQL fallback
    fallback = parse_structured_sql_plan("```sql\nSELECT * FROM matches LIMIT 5\n```")
    assert fallback["sql"] == "SELECT * FROM matches LIMIT 5"
    assert fallback["confidence"] == 0.7


def test_cost_estimation_and_feedback_flywheel(tmp_path):
    from core.cost import estimate_cost_usd
    from db_logs import log_chat, record_feedback, get_verified_few_shots, get_observability_summary

    cost = estimate_cost_usd("qwen/qwen3.8-27b", 1000, 500)
    assert cost > 0

    log_db = str(tmp_path / "logs.db")
    log_id = log_chat(
        "s1",
        "assistant",
        "Virat Kohli scored 741 runs.",
        sql_generated="SELECT batter, SUM(batsman_runs) FROM deliveries GROUP BY batter LIMIT 1",
        model_slug="qwen/qwen3.8-27b",
        llm_time_ms=400.0,
        db_time_ms=12.0,
        retries=0,
        is_cached=False,
        input_tokens=500,
        output_tokens=120,
        estimated_cost_usd=cost,
        confidence=0.95,
        question_text="Top scorer in 2024",
        db_path=log_db,
    )
    assert log_id is not None
    assert record_feedback(log_id, 1, db_path=log_db) is True

    shots = get_verified_few_shots(limit=3, db_path=log_db)
    assert len(shots) == 1 and shots[0][0] == "Top scorer in 2024"

    summary = get_observability_summary(db_path=log_db)
    assert summary["total_tokens"] == 620
    assert summary["positive_feedback"] == 1
    assert summary["avg_confidence"] == 0.95


# ---------- v3.1 DB Manager & Schema Tests ----------
def test_db_manager_csv_import_and_schema(tmp_path, monkeypatch):
    from core import db_manager

    monkeypatch.setattr(db_manager, "UPLOADS_DIR", str(tmp_path / "uploads"))
    csv_bytes = b"Player Name,Total Runs,2024 Avg\nV Kohli,741,61.75\nRD Gaikwad,583,53.0\n"
    created = db_manager.import_csv_to_sqlite("my-sales data.csv", csv_bytes)
    assert created["table"] == "my_sales_data"
    assert created["row_count"] == 2
    assert created["columns"] == ["player_name", "total_runs", "col_2_2024_avg"]

    path = db_manager.resolve_db_path(created["id"])
    assert os.path.exists(path)

    conn = open_readonly_connection(path)
    try:
        info = db_manager.inspect_schema(conn, sample_rows=2)
        assert len(info["tables"]) == 1
        assert info["tables"][0]["row_count"] == 2
        assert "my_sales_data" in info["ddl"]
    finally:
        conn.close()

    # Path traversal blocked
    with pytest.raises(ValueError):
        db_manager.resolve_db_path("../secret")

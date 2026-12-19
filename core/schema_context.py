"""
core/schema_context.py - Rich schema prompting & entity grounding for Text-to-SQL.

Fixes the #1 accuracy killer in IPL Text-to-SQL:
- Adds explicit FK relationship (`deliveries.match_id = matches.id`).
- Injects distinct categorical values (seasons, team names incl. RCB rename,
  dismissal kinds, extras types) directly from SQLite.
- Injects a few real sample rows so the LLM sees actual player name format (`V Kohli`, not `Virat Kohli`).
- Provides `suggest_entity_matches()` for empty-result semantic self-healing.
"""

import re
import sqlite3

FEW_SHOT_EXAMPLES = """
-- Few-shot examples (follow these conventions):
-- Q: Top 5 run scorers in 2023?
SELECT d.batter, SUM(d.batsman_runs) AS total_runs
FROM deliveries d
JOIN matches m ON d.match_id = m.id
WHERE m.season = '2023'
GROUP BY d.batter
ORDER BY total_runs DESC
LIMIT 5;

-- Q: How many wickets did Jasprit Bumrah take in 2024?
SELECT COUNT(*) AS wickets
FROM deliveries d
JOIN matches m ON d.match_id = m.id
WHERE d.bowler = 'JJ Bumrah'
  AND m.season = '2024'
  AND d.is_wicket = 1
  AND d.dismissal_kind NOT IN ('run out', 'retired hurt', 'retired out', 'obstructing the field');
""".strip()

RELATIONSHIP_NOTES = """
-- Key Relationships & Data Notes:
-- 1. deliveries.match_id joins to matches.id.
-- 2. Player names in deliveries (batter, bowler, non_striker, player_dismissed) and matches (player_of_match)
--    use abbreviated initials like 'V Kohli', 'RG Sharma', 'MS Dhoni', 'JJ Bumrah', 'HH Pandya'.
-- 3. Team rename note: BOTH 'Royal Challengers Bangalore' and 'Royal Challengers Bengaluru' exist!
--    When querying RCB across 2021-2024, match BOTH names.
-- 4. Bowler wickets exclude 'run out', 'retired hurt', 'retired out', 'obstructing the field'.
-- 5. `season` is TEXT ('2021', '2022', '2023', '2024').
-- 6. Valid balls faced (for strike rate) exclude wides (`extras_type != 'wides' OR extras_type IS NULL`).
-- 7. On `SELECT DISTINCT` list queries, always add `WHERE <col> IS NOT NULL` to avoid NULL rows.
""".strip()

CATEGORICAL_COLUMNS = [
    ("matches", "season"),
    ("matches", "match_type"),
    ("matches", "winner"),
    ("deliveries", "dismissal_kind"),
    ("deliveries", "extras_type"),
]


def build_enriched_schema(base_schema: str, conn: sqlite3.Connection | None = None) -> str:
    """Combine base CREATE TABLE DDL with FK hints, distinct categorical values, and sample rows."""
    parts = [base_schema.strip(), "", RELATIONSHIP_NOTES]

    if conn is not None:
        cur = conn.cursor()
        cat_lines = ["-- Distinct categorical values in DB:"]
        for table, col in CATEGORICAL_COLUMNS:
            try:
                vals = [
                    r[0]
                    for r in cur.execute(
                        f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL ORDER BY {col} LIMIT 25"
                    ).fetchall()
                ]
                if vals:
                    cat_lines.append(f"-- {table}.{col}: {vals}")
            except Exception:
                continue
        if len(cat_lines) > 1:
            parts.extend(["", "\n".join(cat_lines)])

        # Sample player names so the model follows the exact abbreviated format
        try:
            sample_batters = [
                r[0]
                for r in cur.execute(
                    "SELECT batter FROM deliveries GROUP BY batter ORDER BY SUM(batsman_runs) DESC LIMIT 12"
                ).fetchall()
            ]
            if sample_batters:
                parts.append(f"-- Top batter name formats: {sample_batters}")
        except Exception:
            pass

    parts.extend(["", FEW_SHOT_EXAMPLES])
    return "\n".join(parts)


_STOPWORDS = frozenset({
    "the", "who", "what", "when", "where", "which", "how", "many", "much", "most",
    "top", "best", "worst", "runs", "run", "wickets", "wicket", "matches", "match",
    "scored", "took", "taken", "won", "win", "wins", "lost", "in", "by", "of", "for",
    "and", "or", "with", "from", "to", "a", "an", "is", "are", "was", "were", "ipl",
    "season", "year", "team", "teams", "player", "players", "batter", "bowler", "over",
    "overs", "ball", "balls", "sixes", "fours", "strike", "rate", "average", "economy",
    "list", "show", "give", "me", "all", "total", "count", "highest", "lowest", "last",
    "first", "between", "against", "vs", "than", "more", "less", "have", "has", "did",
})


def suggest_entity_matches(question: str, conn: sqlite3.Connection, limit: int = 8) -> dict[str, list[str]]:
    """
    Lightweight entity lookup for empty-result self-healing.
    Extracts candidate words (e.g., surnames like 'Kohli', 'Bumrah', 'Gill') and
    queries matching distinct players/teams from SQLite.
    """
    tokens = re.findall(r"[A-Za-z]{3,}", question or "")
    candidates = [t for t in tokens if t.lower() not in _STOPWORDS]
    if not candidates:
        return {}

    hints: dict[str, list[str]] = {}
    cur = conn.cursor()

    def _lookup(table: str, col: str, label: str):
        matches: list[str] = []
        for term in candidates[:5]:
            try:
                rows = cur.execute(
                    f"SELECT DISTINCT {col} FROM {table} WHERE {col} LIKE ? LIMIT 5",
                    (f"%{term}%",),
                ).fetchall()
                for (val,) in rows:
                    if val and val not in matches:
                        matches.append(val)
            except Exception:
                continue
        if matches:
            hints[label] = matches[:limit]

    _lookup("deliveries", "batter", "matching_batters")
    _lookup("deliveries", "bowler", "matching_bowlers")
    _lookup("matches", "winner", "matching_teams")
    return hints

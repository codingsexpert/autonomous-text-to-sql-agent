"""
core/semantic_layer.py - Declarative metric dictionary & entity alias grounding.

Provides structured business metric formulas and team aliases so the LLM
doesn't rely solely on loose prose notes when generating complex analytics SQL.
"""

import re

METRIC_DEFINITIONS: dict[str, dict] = {
    "strike_rate": {
        "keywords": ["strike rate", "sr", "scoring rate", "fastest"],
        "formula": "ROUND(100.0 * SUM(d.batsman_runs) / NULLIF(SUM(CASE WHEN d.extras_type != 'wides' OR d.extras_type IS NULL THEN 1 ELSE 0 END), 0), 2)",
        "notes": "Exclude wides from balls faced. Usually filter batters with minimum balls (e.g., >= 100 balls) when ranking.",
    },
    "economy_rate": {
        "keywords": ["economy", "econ", "most economical", "conceded"],
        "formula": "ROUND(6.0 * SUM(CASE WHEN d.extras_type IN ('byes', 'legbyes') THEN 0 ELSE d.total_runs END) / NULLIF(SUM(CASE WHEN d.extras_type IN ('wides', 'noballs') THEN 0 ELSE 1 END), 0), 2)",
        "notes": "Legal deliveries exclude wides and noballs; bowler runs exclude byes and legbyes.",
    },
    "bowling_wickets": {
        "keywords": ["wicket", "wickets", "bowler", "purple cap", "most wickets", "dismissal"],
        "formula": "SUM(CASE WHEN d.is_wicket = 1 AND d.dismissal_kind NOT IN ('run out', 'retired hurt', 'retired out', 'obstructing the field') THEN 1 ELSE 0 END)",
        "notes": "Bowler wickets exclude run outs, retired hurt/out, and obstructing the field.",
    },
    "batting_average": {
        "keywords": ["average", "avg", "batting avg"],
        "formula": "ROUND(1.0 * SUM(d.batsman_runs) / NULLIF(SUM(CASE WHEN d.player_dismissed = d.batter THEN 1 ELSE 0 END), 0), 2)",
        "notes": "Batting average divides total batsman_runs by number of times the batter was dismissed.",
    },
    "win_percentage": {
        "keywords": ["win percentage", "win rate", "win pct", "winning percentage"],
        "formula": "ROUND(100.0 * SUM(CASE WHEN winner = team THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2)",
        "notes": "Count matches played as either team1 or team2 when computing team win percentage.",
    },
    "boundaries": {
        "keywords": ["six", "sixes", "four", "fours", "boundary", "boundaries", "6s", "4s"],
        "formula": "Fours: SUM(CASE WHEN d.batsman_runs = 4 THEN 1 ELSE 0 END); Sixes: SUM(CASE WHEN d.batsman_runs = 6 THEN 1 ELSE 0 END)",
        "notes": "Use batsman_runs = 4 for fours and batsman_runs = 6 for sixes.",
    },
    "dot_balls": {
        "keywords": ["dot", "dot ball", "dot balls"],
        "formula": "SUM(CASE WHEN d.total_runs = 0 THEN 1 ELSE 0 END)",
        "notes": "A dot ball has total_runs = 0.",
    },
}

TEAM_ALIASES: dict[str, list[str]] = {
    "rcb": ["Royal Challengers Bangalore", "Royal Challengers Bengaluru"],
    "bangalore": ["Royal Challengers Bangalore", "Royal Challengers Bengaluru"],
    "bengaluru": ["Royal Challengers Bangalore", "Royal Challengers Bengaluru"],
    "csk": ["Chennai Super Kings"],
    "chennai": ["Chennai Super Kings"],
    "mi": ["Mumbai Indians"],
    "mumbai": ["Mumbai Indians"],
    "kkr": ["Kolkata Knight Riders"],
    "kolkata": ["Kolkata Knight Riders"],
    "srh": ["Sunrisers Hyderabad"],
    "hyderabad": ["Sunrisers Hyderabad"],
    "rr": ["Rajasthan Royals"],
    "rajasthan": ["Rajasthan Royals"],
    "dc": ["Delhi Capitals"],
    "delhi": ["Delhi Capitals"],
    "pbks": ["Punjab Kings"],
    "punjab": ["Punjab Kings"],
    "gt": ["Gujarat Titans"],
    "gujarat": ["Gujarat Titans"],
    "lsg": ["Lucknow Super Giants"],
    "lucknow": ["Lucknow Super Giants"],
}


def build_semantic_hint(question: str) -> str:
    """
    Dynamically link only the relevant metric definitions and team aliases
    for the user's question (keeps prompts lean and accurate).
    """
    q = (question or "").lower()
    if not q:
        return ""

    blocks: list[str] = []

    matched_metrics = []
    for name, spec in METRIC_DEFINITIONS.items():
        if any(kw in q for kw in spec["keywords"]):
            matched_metrics.append(
                f"- {name}: `{spec['formula']}` ({spec['notes']})"
            )
    if matched_metrics:
        blocks.append("Relevant Metric Definitions:\n" + "\n".join(matched_metrics))

    matched_teams = []
    tokens = set(re.findall(r"[a-z0-9]+", q))
    for alias, canonical in TEAM_ALIASES.items():
        if alias in tokens:
            matched_teams.append(f"- '{alias.upper()}' -> {canonical}")
    if matched_teams:
        blocks.append("Resolved Team Aliases:\n" + "\n".join(sorted(set(matched_teams))))

    return "\n\n".join(blocks)

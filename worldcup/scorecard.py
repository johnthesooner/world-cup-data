"""Score the published 2026 forecast against what happened.

The forecast in ``reports/wc2026_forecast.md`` was committed on 2 June 2026, nine
days before the tournament. This module reads that file as published, compares it
with the results in ``wc2026_results.csv``, and never edits it.

The forecast listed chances of reaching each round, not single-match chances. Those come
from the same goal model, fitted again on the same matches and saved in
``wc2026_model_params.json``. They are saved because a new fit moves slightly between
computers: see ``load_model_params``.

Two comparisons put the scores in context:

- a no-skill guess, which gives every team or result the same base-rate chance
- the ELO ratings this project already computed. That comparison was chosen after
  the tournament, so it explains the forecast's errors and is not a second forecast.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.linear_model import LogisticRegression

from . import config
from .models import DCParams, _walk_elo, current_elo_ratings
from .tournament import DRAW_TO_MODEL, _expected_goals
from .utils import df_to_markdown

log = logging.getLogger(__name__)

RESULTS_PATH = Path(__file__).parent / "wc2026_results.csv"
PARAMS_PATH = Path(__file__).parent / "wc2026_model_params.json"
FORECAST_PATH = config.REPORTS_DIR / "wc2026_forecast.md"
KICKOFF = "2026-06-11"
ELO_FIT_FROM = "2002-01-01"

# (forecast column, stage whose teams reached it, label)
STAGES = [
    ("group_advance_pct", "r32", "Reach the round of 32"),
    ("r16_pct", "r16", "Reach the round of 16"),
    ("qf_pct", "qf", "Reach the quarter-finals"),
    ("sf_pct", "sf", "Reach the semi-finals"),
    ("final_pct", "final", "Reach the final"),
    ("champion_pct", "champion", "Win the title"),
]


def load_published_forecast(path: Path = FORECAST_PATH) -> pd.DataFrame:
    """Read the championship table from the forecast report, exactly as published."""
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("|")]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    rows = []
    for line in lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != len(header):
            break  # the group tables that follow have fewer columns
        rows.append(cells)
    df = pd.DataFrame(rows, columns=header)
    for col, _, _ in STAGES:
        df[col] = df[col].str.rstrip("%").astype(float) / 100
    df["team"] = df["team"].replace(DRAW_TO_MODEL)
    return df


def load_results(path: Path = RESULTS_PATH) -> pd.DataFrame:
    return pd.read_csv(path, keep_default_na=False)


def load_model_params(path: Path = PARAMS_PATH) -> DCParams:
    """The goal model's ratings, as fitted on World Cup finals from 1994 to 2022.

    China and Trinidad and Tobago never scored in those matches, so their best attack rating
    is minus infinity and the optimizer stops at a point that depends on the computer. The
    ratings must sum to zero, so that point shifts every other team against the zero that
    first-time teams are given. Scoring one saved fit keeps the scorecard reproducible.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    return DCParams(
        teams=raw["teams"],
        attack=np.array(raw["attack"]),
        defense=np.array(raw["defense"]),
        home_adv=raw["home_adv"],
        rho=raw["rho"],
        latest_date=raw["latest_date"],
    )


def _winner(match: pd.Series) -> str:
    if match["home_score"] == match["away_score"]:
        return str(match["shootout_winner"])
    return str(match["home_team"] if match["home_score"] > match["away_score"] else match["away_team"])


def teams_by_stage(results: pd.DataFrame) -> dict[str, set[str]]:
    """Which teams actually reached each stage."""
    reached = {
        stage: set(grp["home_team"]) | set(grp["away_team"])
        for stage, grp in results.groupby("stage")
    }
    reached["champion"] = {_winner(results[results["stage"] == "final"].iloc[0])}
    return reached


def score_stages(forecast: pd.DataFrame, reached: dict[str, set[str]]) -> pd.DataFrame:
    """Brier score per stage against giving every team the same chance."""
    rows = []
    for col, stage, label in STAGES:
        hit = forecast["team"].isin(reached[stage]).astype(float)
        base = len(reached[stage]) / len(forecast)
        brier = float(((forecast[col] - hit) ** 2).mean())
        no_skill = base * (1 - base)
        top = forecast.nlargest(len(reached[stage]), col)["team"]
        rows.append({
            "question": label,
            "forecast_brier": round(brier, 4),
            "no_skill_brier": round(no_skill, 4),
            "improvement": 1 - brier / no_skill,
            "picks_right": f"{int(top.isin(reached[stage]).sum())} of {len(reached[stage])}",
        })
    return pd.DataFrame(rows)


# ── Group matches: win / draw / loss ──────────────────────────────────────────

def ranked_probability_score(probs: np.ndarray, outcome: np.ndarray) -> np.ndarray:
    """Per-match RPS for (loss, draw, win) probabilities. 0 is perfect, lower is better."""
    actual = np.eye(3)[outcome]
    gaps = np.cumsum(probs, axis=1) - np.cumsum(actual, axis=1)
    return (gaps[:, :2] ** 2).sum(axis=1) / 2


def _outcome(home: pd.Series, away: pd.Series) -> np.ndarray:
    return (np.sign(home.to_numpy() - away.to_numpy()) + 1).astype(int)


def poisson_probs(params: DCParams, matches: pd.DataFrame, max_goals: int = 15) -> np.ndarray:
    """(loss, draw, win) for the first-listed team, from the forecast's own goal model."""
    goals = np.arange(max_goals + 1)
    out = []
    for m in matches.itertuples():
        lam, mu = _expected_goals(params, m.home_team, m.away_team, bool(m.neutral))
        grid = np.outer(poisson.pmf(goals, lam), poisson.pmf(goals, mu))
        grid /= grid.sum()
        out.append([np.triu(grid, 1).sum(), np.trace(grid), np.tril(grid, -1).sum()])
    return np.array(out)


def elo_probs(conn: sqlite3.Connection, matches: pd.DataFrame) -> np.ndarray:
    """(loss, draw, win) from ELO gaps, using only matches played before kickoff."""
    walked, _ = _walk_elo(conn)
    past = walked[
        (walked["match_date"] >= ELO_FIT_FROM)
        & (walked["match_date"] < KICKOFF)
        & (walked["tournament"] != "Friendly")
    ]
    x = np.c_[(past["home_elo_pre"] - past["away_elo_pre"]) / 100, 1 - past["neutral"]]
    model = LogisticRegression(max_iter=1000).fit(x, _outcome(past["home_score"], past["away_score"]))

    elo = current_elo_ratings(conn)
    gap = matches["home_team"].map(elo) - matches["away_team"].map(elo)
    return model.predict_proba(np.c_[gap / 100, 1 - matches["neutral"]])


def base_rate_probs(conn: sqlite3.Connection, n: int) -> np.ndarray:
    """Share of losses, draws and wins for first-listed teams, World Cups 1994–2022."""
    past = pd.read_sql_query(
        "SELECT home_score, away_score FROM world_cup_matches "
        "WHERE match_date BETWEEN '1994-01-01' AND '2022-12-31'", conn)
    share = np.bincount(_outcome(past["home_score"], past["away_score"]), minlength=3) / len(past)
    return np.tile(share, (n, 1))


def paired_interval(diff: np.ndarray, n_boot: int = 10_000, seed: int = 42) -> tuple[float, float]:
    """95% bootstrap interval for the mean of a per-match difference."""
    rng = np.random.default_rng(seed)
    means = diff[rng.integers(0, len(diff), (n_boot, len(diff)))].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def score_group_matches(conn: sqlite3.Connection, results: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Score three sets of win/draw/loss probabilities on the 72 group matches."""
    group = results[results["stage"] == "group"].reset_index(drop=True)
    outcome = _outcome(group["home_score"], group["away_score"])
    probs = {
        "Goal model behind the forecast (Poisson)": poisson_probs(load_model_params(), group),
        "ELO ratings (added afterwards)": elo_probs(conn, group),
        "No skill (past World Cup averages)": base_rate_probs(conn, len(group)),
    }
    rps = {name: ranked_probability_score(p, outcome) for name, p in probs.items()}
    table = pd.DataFrame([
        {"method": name, "mean_rps": round(float(score.mean()), 4),
         "most_likely_result_right": f"{int((probs[name].argmax(axis=1) == outcome).sum())} of {len(group)}"}
        for name, score in rps.items()
    ])
    goal, elo, none = rps.values()
    gaps = {
        "none_minus_goal": (float((none - goal).mean()), *paired_interval(none - goal)),
        "goal_minus_elo": (float((goal - elo).mean()), *paired_interval(goal - elo)),
        "none_minus_elo": (float((none - elo).mean()), *paired_interval(none - elo)),
    }
    return table, gaps


# ── Report ────────────────────────────────────────────────────────────────────

def _chart(
    forecast: pd.DataFrame,
    reached: dict[str, set[str]],
    name: str = "wc2026_scorecard.png",
    teams: int = 16,
    figsize: tuple[float, float] = (9, 6),
    dpi: int = 130,
) -> Path:
    """Title chances as published, with the four semi-finalists picked out."""
    top = forecast.nlargest(teams, "champion_pct").iloc[::-1]
    semis = top["team"].isin(reached["sf"])
    fig, ax = plt.subplots(figsize=figsize)
    ax.barh(top["team"], top["champion_pct"] * 100, color=np.where(semis, "#1a6b3c", "#c9ced6"))
    for i, row in enumerate(top.itertuples()):
        note = ""
        if row.team in reached["champion"]:
            note = "  champion"
        elif row.team in reached["final"]:
            note = "  runner-up"
        elif row.team in reached["sf"]:
            note = "  semi-finalist"
        ax.text(row.champion_pct * 100 + 0.15, i, f"{row.champion_pct * 100:.1f}%{note}", va="center", fontsize=9)
    ax.set_xlim(0, 14)
    ax.set_xlabel("Chance of winning the title, as published on 2 June 2026 (%)")
    ax.set_title("The forecast's top three all missed the semi-finals", loc="left", fontsize=13)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path = config.CHART_DIR / name
    fig.savefig(path, dpi=dpi)
    plt.close(fig)
    return path


def _gap(values: tuple[float, float, float]) -> str:
    mean, lo, hi = values
    return f"{mean:+.4f} (95% interval {lo:+.4f} to {hi:+.4f})"


def generate_scorecard(conn: sqlite3.Connection, out_path: Path | None = None) -> Path:
    """Write ``reports/wc2026_scorecard.md`` and its chart."""
    out_path = out_path or config.REPORTS_DIR / "wc2026_scorecard.md"
    forecast, results = load_published_forecast(), load_results()
    reached = teams_by_stage(results)
    stages = score_stages(forecast, reached)
    matches, gaps = score_group_matches(conn, results)
    _chart(forecast, reached)
    # The website's link preview: 1200 x 630 pixels, and few enough teams to read when small.
    _chart(forecast, reached, name="wc2026_share.png", teams=9, figsize=(8, 4.2), dpi=150)

    elo = current_elo_ratings(conn)
    ranks = forecast[["team", "champion_pct"]].copy()
    ranks["forecast_rank"] = ranks["champion_pct"].rank(ascending=False, method="min").astype(int)
    ranks["elo_rank"] = ranks["team"].map(elo).rank(ascending=False, method="min").astype(int)
    order = {"champion": "Champion", "final": "Runner-up", "sf": "Semi-finalist"}
    ranks["result"] = [
        next((label for stage, label in order.items() if team in reached[stage]), "")
        for team in ranks["team"]
    ]
    watched = ranks[(ranks["result"] != "") | (ranks["forecast_rank"] <= 5)]
    elo_right = int(ranks.nsmallest(32, "elo_rank")["team"].isin(reached["r32"]).sum())

    missed = forecast[~forecast["team"].isin(reached["r32"])].nlargest(3, "group_advance_pct")
    surprise = forecast[forecast["team"].isin(reached["r32"])].nsmallest(3, "group_advance_pct")

    def named(df: pd.DataFrame) -> str:
        return ", ".join(f"{r.team} ({r.group_advance_pct:.0%})" for r in df.itertuples())

    text = f"""# How the 2026 World Cup forecast did

The [forecast](wc2026_forecast.md) was committed on 2 June 2026, nine days before the first
match. Nothing in it has been changed since. This page is generated by `worldcup score`.

![Title chances as published](../charts/wc2026_scorecard.png)

## Stage by stage

A Brier score is the average squared gap between a probability and what happened, so lower is
better. "No skill" gives all 48 teams the same chance.

{df_to_markdown(stages, pct_cols={"improvement"})}

- Biggest misses among teams that went out in the groups: {named(missed)}.
- Biggest surprises among teams that advanced: {named(surprise)}.
- One tournament is a small sample. The title row rests on a single winner.

## Group matches

The ranked probability score (RPS) covers win, draw and loss together. Lower is better.

{df_to_markdown(matches)}

- No skill minus goal model: {_gap(gaps["none_minus_goal"])}
- No skill minus ELO: {_gap(gaps["none_minus_elo"])}
- Goal model minus ELO: {_gap(gaps["goal_minus_elo"])}

An interval that includes zero means 72 matches can't separate the two methods.

## Ranks before the tournament

{df_to_markdown(watched, pct_cols={"champion_pct"})}

ELO's 32 highest-rated teams included {elo_right} of the 32 that advanced.

## What to know about the comparison

- **The ELO column is hindsight.** The ratings use only matches played before the tournament, but
  the decision to compare them was made after it.
- **The goal model learned only from World Cup finals, 1994 to 2022.** Some teams were rated on three
  matches. ELO uses every international.
- **Seven teams had no matches in that data, and their rating was partly arbitrary.** They were given
  zero, which was meant to be average. The average rated team was about 0.37 in attack and 0.36 in
  defense, so they started below it. Two teams that never scored set where zero fell.
- **The match table uses one saved fit of the model,** on the same matches as the forecast. A new
  fit on another computer moved the goal model's score by 0.0003.
- **The simulation approximated the knockout bracket**, because the real one had not been coded in.
- **The simulation drew each side's goals independently.** The low-score correction was fitted but
  was not used when simulating scores.

Results: [martj42/international_results](https://github.com/martj42/international_results) (CC0),
commit `ca84241`. Scores include extra time.
"""
    out_path.write_text(text, encoding="utf-8")
    log.info("Scorecard written -> %s", out_path)
    return out_path

"""2026 FIFA World Cup group-stage simulation and knockout bracket forecast.

Public API
----------
simulate_tournament(params, n_sims, rng_seed) -> pd.DataFrame
    Full Monte Carlo: group stage + R32 → Final.
    Returns per-team qualification / deep-run / champion probabilities.

generate_forecast(conn, n_sims, out_path) -> Path
    Fits Poisson-DC model, runs simulation, writes reports/wc2026_forecast.md.

Notes on team name resolution
------------------------------
The fixture JSON uses official 2026 FIFA draw names. The Poisson-DC model was
trained on martj42/international_results, which uses English team names. The
mapping DRAW_TO_MODEL handles the discrepancies. Teams that never played in a
World Cup finals (Curaçao, Haiti, Jordan, Iraq, Uzbekistan, DR Congo, Cabo
Verde) receive the global-mean parameters (attack=0, defense=0), which
corresponds to about 1.0 expected goal per side on neutral ground — a
conservative but honest estimate for WC debutants.
"""

from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config
from .models import fit_poisson_dc

log = logging.getLogger(__name__)

# ── Fixture data ──────────────────────────────────────────────────────────────
FIXTURES_PATH = Path(__file__).parent / "wc2026_fixtures.json"

# ── Team name aliases (2026 draw name → martj42 dataset name) ─────────────────
DRAW_TO_MODEL: dict[str, str] = {
    "Korea Republic": "South Korea",
    "Türkiye": "Turkey",
    "Côte d'Ivoire": "Ivory Coast",
    "Cabo Verde": "Cape Verde",
    "Czechia": "Czech Republic",
}


def _dc_name(team: str, known: set[str]) -> str | None:
    """Return the model training name for `team`, or None if absent from model."""
    if team in known:
        return team
    mapped = DRAW_TO_MODEL.get(team)
    if mapped and mapped in known:
        return mapped
    return None


def _load_fixtures() -> dict:
    return json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))


def _is_neutral(home_team: str, venue: str, host_venues: dict) -> bool:
    """Return False (home advantage) only when a host nation plays in their own
    venue. Every other match is neutral ground — the 2026 WC is tri-hosted."""
    venues_for_host = host_venues.get(home_team, [])
    if venue in venues_for_host:
        return False
    return True


# ── Expected-goals computation ────────────────────────────────────────────────

def _expected_goals(
    params: dict,
    home: str,
    away: str,
    neutral: bool,
) -> tuple[float, float]:
    """Return (λ_home, μ_away) using DC parameters; falls back to 0 for unknowns."""
    known = set(params["teams"])
    t_idx = {t: i for i, t in enumerate(params["teams"])}

    h_dc = _dc_name(home, known)
    a_dc = _dc_name(away, known)

    ha = 0.0 if neutral else params["home_adv"]

    h_atk = params["attack"][t_idx[h_dc]] if h_dc is not None else 0.0
    h_def = params["defense"][t_idx[h_dc]] if h_dc is not None else 0.0
    a_atk = params["attack"][t_idx[a_dc]] if a_dc is not None else 0.0
    a_def = params["defense"][t_idx[a_dc]] if a_dc is not None else 0.0

    lam = math.exp(h_atk - a_def + ha)
    mu = math.exp(a_atk - h_def)
    return lam, mu


def _sample_score(lam: float, mu: float, rng: np.random.Generator) -> tuple[int, int]:
    """Draw a match scoreline from independent Poisson distributions."""
    return int(rng.poisson(lam)), int(rng.poisson(mu))


# ── Group-stage simulation ────────────────────────────────────────────────────

def _simulate_group(
    params: dict,
    teams: list[str],
    matches: list[dict],
    host_venues: dict,
    rng: np.random.Generator,
) -> list[dict]:
    """Simulate one group's round-robin.

    Returns standings sorted 1st–4th:
    [{team, pts, gf, ga, gd, won, drawn, lost}]

    Tiebreakers in order: points → goal-difference → goals-scored →
    head-to-head points → head-to-head goal-difference → random draw.
    """
    stats: dict[str, dict] = {
        t: {"pts": 0, "gf": 0, "ga": 0, "won": 0, "drawn": 0, "lost": 0}
        for t in teams
    }
    # h2h[a][b] = {'pts': x, 'gd': y}  — a's record against b specifically
    h2h: dict[str, dict[str, dict]] = {t: {u: {"pts": 0, "gd": 0} for u in teams} for t in teams}

    for m in matches:
        h, a = m["home"], m["away"]
        neutral = _is_neutral(h, m.get("venue", ""), host_venues)
        lam, mu = _expected_goals(params, h, a, neutral)
        hg, ag = _sample_score(lam, mu, rng)

        stats[h]["gf"] += hg
        stats[h]["ga"] += ag
        stats[a]["gf"] += ag
        stats[a]["ga"] += hg
        h2h[h][a]["gd"] += hg - ag
        h2h[a][h]["gd"] += ag - hg

        if hg > ag:
            stats[h]["pts"] += 3
            stats[h]["won"] += 1
            stats[a]["lost"] += 1
            h2h[h][a]["pts"] += 3
        elif hg < ag:
            stats[a]["pts"] += 3
            stats[a]["won"] += 1
            stats[h]["lost"] += 1
            h2h[a][h]["pts"] += 3
        else:
            stats[h]["pts"] += 1
            stats[h]["drawn"] += 1
            stats[a]["pts"] += 1
            stats[a]["drawn"] += 1
            h2h[h][a]["pts"] += 1
            h2h[a][h]["pts"] += 1

    rows = []
    for t, s in stats.items():
        s["gd"] = s["gf"] - s["ga"]
        s["team"] = t
        rows.append(dict(s))

    # Sort: pts → gd → gf, then h2h pts → h2h gd, then random tiebreak
    noise = rng.random(len(rows))

    def _sort_key(idx_row: tuple[int, dict]) -> tuple:
        idx, r = idx_row
        t = r["team"]
        # For brevity, h2h stats are vs ALL other teams in the group
        # (strictly correct only for 2-way ties, but a reasonable approximation)
        h2h_pts = sum(h2h[t][u]["pts"] for u in teams if u != t)
        h2h_gd = sum(h2h[t][u]["gd"] for u in teams if u != t)
        return (r["pts"], r["gd"], r["gf"], h2h_pts, h2h_gd, noise[idx])

    indexed = list(enumerate(rows))
    indexed.sort(key=_sort_key, reverse=True)
    return [r for _, r in indexed]


# ── Third-place team selection ────────────────────────────────────────────────

def _pick_best_thirds(thirds: list[dict], rng: np.random.Generator) -> list[str]:
    """Select the 8 best third-place teams from 12 groups.

    Ranking: points → goal-difference → goals-scored → random tiebreak.
    """
    noise = rng.random(len(thirds))
    indexed = list(enumerate(thirds))
    indexed.sort(
        key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"], noise[x[0]]),
        reverse=True,
    )
    return [r["team"] for _, r in indexed[:8]]


# ── Knockout-round simulation ─────────────────────────────────────────────────

def _ko_winner(
    params: dict,
    team_a: str,
    team_b: str,
    rng: np.random.Generator,
) -> str:
    """Simulate one knockout match. Drawn 90-min outcome → 50/50 coin-flip."""
    lam, mu = _expected_goals(params, team_a, team_b, neutral=True)
    hg, ag = _sample_score(lam, mu, rng)
    if hg > ag:
        return team_a
    if ag > hg:
        return team_b
    # Draw → shootout (50/50)
    return team_a if rng.random() < 0.5 else team_b


def _build_knockout_bracket(
    all_standings: dict[str, list[dict]],
    best_thirds: list[str],
) -> list[str]:
    """Arrange 32 qualified teams into a seeded single-elimination bracket.

    Seeding strategy:
      1–12  = group winners (A1 … L1)
      13–24 = group runners-up (A2 … L2)
      25–32 = 8 best third-place teams (already ranked by pts/gd/gf)

    Bracket positions follow the standard 32-team seeded layout so that the
    top 2 seeds can only meet in the Final and seeds 1–4 can only meet in SFs.
    This is an approximation of the official R32 bracket (not yet published
    by FIFA at the time of the draw); update _SEED_POSITIONS when it is.
    """
    groups = sorted(all_standings.keys())
    winners = [all_standings[g][0]["team"] for g in groups]
    runners_up = [all_standings[g][1]["team"] for g in groups]
    seeds = winners + runners_up + best_thirds  # 12 + 12 + 8 = 32

    # Standard 32-team seeded bracket: 1-indexed seed → bracket position.
    # Ensures seed 1 and seed 2 are on opposite halves of the draw, seed 1
    # can only meet 2, 3, or 4 in the SF/Final.
    # Pattern (pairs in match order): 1v32, 16v17, 9v24, 8v25,
    #   5v28, 12v21, 13v20, 4v29, 6v27, 11v22, 14v19, 3v30,
    #   7v26, 10v23, 15v18, 2v31
    _SEED_POSITIONS = [
        1, 32, 16, 17,  9, 24, 8, 25,
        5, 28, 12, 21, 13, 20, 4, 29,
        6, 27, 11, 22, 14, 19, 3, 30,
        7, 26, 10, 23, 15, 18, 2, 31,
    ]
    return [seeds[pos - 1] for pos in _SEED_POSITIONS]


# ── Full tournament simulation ────────────────────────────────────────────────

def simulate_tournament(
    params: dict,
    n_sims: int = 10_000,
    rng_seed: int | None = 42,
) -> pd.DataFrame:
    """Monte Carlo simulation of the 2026 FIFA World Cup.

    Group stage: all 72 round-robin matches simulated per run; group
    standings computed with full tiebreaker logic. Top-2 per group plus
    the 8 best third-place teams (32 total) advance. Knockout R32 →
    Final: seeded bracket, draws resolved 50/50.

    Returns a DataFrame sorted by champion_pct:
    team | group | group_advance_pct | r16_pct | qf_pct | sf_pct |
    final_pct | champion_pct
    """
    fixtures = _load_fixtures()
    groups_map: dict[str, list[str]] = fixtures["groups"]
    host_venues: dict[str, list[str]] = fixtures["host_venues"]

    # Organise matches by group
    group_matches: dict[str, list[dict]] = {}
    for m in fixtures["matches"]:
        group_matches.setdefault(m["group"], []).append(m)

    # Map each team to its group
    team_group = {t: g for g, ts in groups_map.items() for t in ts}
    all_teams = list(team_group.keys())

    # Log which 2026 teams are absent from the DC model (will use fallback)
    known = set(params["teams"])
    missing = [t for t in all_teams if _dc_name(t, known) is None]
    if missing:
        log.info(
            "  forecast  %d teams use DC fallback (no WC finals history): %s",
            len(missing),
            ", ".join(sorted(missing)),
        )

    counts: dict[str, dict[str, int]] = {
        t: {"advance": 0, "r16": 0, "qf": 0, "sf": 0, "final": 0, "champion": 0}
        for t in all_teams
    }

    rng = np.random.default_rng(rng_seed)

    for _ in range(n_sims):
        # 1. Group stage
        all_standings: dict[str, list[dict]] = {}
        for grp, teams in groups_map.items():
            all_standings[grp] = _simulate_group(
                params, teams, group_matches[grp], host_venues, rng
            )

        # 2. Identify qualifiers
        thirds: list[dict] = []
        for _grp, standings in all_standings.items():
            counts[standings[0]["team"]]["advance"] += 1
            counts[standings[1]["team"]]["advance"] += 1
            thirds.append(standings[2])

        best_thirds = _pick_best_thirds(thirds, rng)
        for t in best_thirds:
            counts[t]["advance"] += 1

        # 3. Knockout bracket (5 rounds: R32→R16→QF→SF→Final)
        #   r16  = survived R32 (16 teams advance to R16)
        #   qf   = survived R16 (8 teams advance to QF)
        #   sf   = survived QF  (4 teams advance to SF)
        #   final = survived SF (2 teams advance to Final)
        #   champion = won the Final
        bracket = _build_knockout_bracket(all_standings, best_thirds)

        pool = list(bracket)
        for round_key in ("r16", "qf", "sf", "final"):
            next_round = []
            for i in range(0, len(pool), 2):
                winner = _ko_winner(params, pool[i], pool[i + 1], rng)
                next_round.append(winner)
            for t in next_round:
                counts[t][round_key] += 1
            pool = next_round

        # After 4 rounds: 32→16→8→4→2 (two finalists remain)
        assert len(pool) == 2, f"Expected 2 finalists, got {len(pool)}"
        champion = _ko_winner(params, pool[0], pool[1], rng)
        counts[champion]["champion"] += 1

    rows = [
        {
            "team": t,
            "group": team_group[t],
            "group_advance_pct": counts[t]["advance"] / n_sims,
            "r16_pct": counts[t]["r16"] / n_sims,
            "qf_pct": counts[t]["qf"] / n_sims,
            "sf_pct": counts[t]["sf"] / n_sims,
            "final_pct": counts[t]["final"] / n_sims,
            "champion_pct": counts[t]["champion"] / n_sims,
        }
        for t in all_teams
    ]
    return (
        pd.DataFrame(rows)
        .sort_values("champion_pct", ascending=False)
        .reset_index(drop=True)
    )


# ── Forecast report ───────────────────────────────────────────────────────────

_FORECAST_INTRO = """\
# 2026 FIFA World Cup — Forecast

Simulated by `worldcup forecast` using a Poisson/Dixon-Coles model fitted on
the last {n_wc} World Cup finals ({years}). {n_sims:,} Monte Carlo runs, each
simulating all 72 group-stage matches and a seeded 32-team knockout bracket.

**How to read this:** *champion_pct* is the fraction of simulations in which
that team won the tournament. The probabilities are model outputs, not
official odds. See methodology notes at the bottom.

*Tournament start: 11 June 2026 · Final: 19 July 2026 · MetLife Stadium, NJ*
"""

_FORECAST_NOTES = """\
## Methodology notes

- **Model**: Poisson regression + Dixon-Coles τ-correction fitted on the last 8
  World Cups (1994–2022) with exponential time-decay (γ=0.10/year).
- **Identifiability constraint**: Σ attack parameters = 0, so ratings are
  relative to the field average.
- **Debutants / teams with no WC finals history** (Curaçao, Haiti, Jordan, Iraq,
  Uzbekistan, DR Congo, Cabo Verde) use the global-mean parameters (attack=0,
  defense=0), corresponding to ≈1.0 expected goal each on neutral ground.
- **Host advantage**: Mexico, Canada, and USA receive home-field advantage only
  when listed as the home team at a venue in their own country.
- **Knockout bracket**: seeded pairing (seed 1 v 32, 2 v 31, …) since the
  official 2026 R32 bracket had not been published at the time of this run.
  Update `worldcup/tournament.py::_build_knockout_bracket` when it is.
- **Draws**: extra-time/shootout outcomes are 50/50 coin-flips (the model has
  no data on shootout-specific skill).
- **Uncertainty**: probabilities for small-probability events (e.g. Cabo Verde
  winning the tournament) have high Monte Carlo variance — treat as order-of-
  magnitude estimates only.
"""


def generate_forecast(
    conn: sqlite3.Connection,
    n_sims: int = 10_000,
    out_path: Path | None = None,
) -> Path:
    """Fit the DC model, run the tournament simulation, write the forecast report."""
    out_path = out_path or (config.REPORTS_DIR / "wc2026_forecast.md")
    config.REPORTS_DIR.mkdir(exist_ok=True)

    log.info("  forecast  fitting Poisson-DC model …")
    params = fit_poisson_dc(conn)

    log.info("  forecast  running %s simulations …", f"{n_sims:,}")
    df = simulate_tournament(params, n_sims=n_sims)

    # ── Championship probability chart ──────────────────────────────────────
    config.CHART_DIR.mkdir(exist_ok=True)
    top20 = df.head(20)
    fig, ax = plt.subplots(figsize=(11, 6))
    bars = ax.barh(
        top20["team"][::-1],
        top20["champion_pct"][::-1] * 100,
        color="#1a6b3c",
    )
    # Annotate bars
    for bar, pct in zip(bars, top20["champion_pct"][::-1], strict=True):
        ax.text(
            bar.get_width() + 0.3,
            bar.get_y() + bar.get_height() / 2,
            f"{pct*100:.1f}%",
            va="center",
            fontsize=8,
        )
    ax.set_xlabel("Championship probability (%)")
    ax.set_title(f"2026 World Cup championship probabilities (top 20, n={n_sims:,})")
    ax.grid(True, axis="x", alpha=0.3)
    fig.tight_layout()
    chart_path = config.CHART_DIR / "wc2026_championship_probs.png"
    fig.savefig(chart_path, dpi=120)
    plt.close(fig)

    # ── Per-group qualification chart ────────────────────────────────────────
    group_chart_path = _write_group_chart(df, n_sims)

    # ── Markdown report ──────────────────────────────────────────────────────
    fixtures = _load_fixtures()
    groups_map: dict[str, list[str]] = fixtures["groups"]

    sections: list[str] = []
    sections.append(
        _FORECAST_INTRO.format(
            n_wc=8,
            years="1994–2022",
            n_sims=n_sims,
        )
    )

    # Championship table
    rel_chart = os.path.relpath(chart_path, out_path.parent)
    sections.append(
        f"## Championship probabilities\n\n"
        f"![Championship probabilities]({rel_chart})\n\n"
        + _df_to_markdown(
            df[["team", "group", "group_advance_pct", "r16_pct",
                "qf_pct", "sf_pct", "final_pct", "champion_pct"]].head(48),
            pct_cols={"group_advance_pct", "r16_pct", "qf_pct",
                      "sf_pct", "final_pct", "champion_pct"},
        )
    )

    # Per-group section
    rel_group = os.path.relpath(group_chart_path, out_path.parent)
    group_sections: list[str] = [
        f"## Group-stage qualification probabilities\n\n"
        f"![Group qualification probabilities]({rel_group})\n"
    ]
    for grp in sorted(groups_map.keys()):
        grp_df = df[df["group"] == grp].sort_values("group_advance_pct", ascending=False)
        group_sections.append(
            f"### Group {grp}\n\n"
            + _df_to_markdown(
                grp_df[["team", "group_advance_pct", "qf_pct", "champion_pct"]],
                pct_cols={"group_advance_pct", "qf_pct", "champion_pct"},
            )
        )
    sections.append("\n\n".join(group_sections))

    sections.append(_FORECAST_NOTES)

    out_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    log.info("Forecast written -> %s", out_path)
    return out_path


def _write_group_chart(df: pd.DataFrame, n_sims: int) -> Path:
    """Small-multiples chart: group-advance probability for each group."""
    fixtures = _load_fixtures()
    groups_map: dict[str, list[str]] = fixtures["groups"]
    groups = sorted(groups_map.keys())
    n_cols = 4
    n_rows = math.ceil(len(groups) / n_cols)

    fig, axes = plt.subplots(n_rows, n_cols, figsize=(14, n_rows * 3.2))
    fig.suptitle(
        f"2026 WC group-advance probability by team (n={n_sims:,})", fontsize=13
    )

    for i, grp in enumerate(groups):
        ax = axes[i // n_cols][i % n_cols]
        grp_df = df[df["group"] == grp].sort_values("group_advance_pct", ascending=False)
        colors = ["#1a6b3c" if j < 2 else "#cc3333" for j in range(len(grp_df))]
        bars = ax.bar(
            grp_df["team"],
            grp_df["group_advance_pct"] * 100,
            color=colors,
        )
        ax.set_title(f"Group {grp}", fontsize=10)
        ax.set_ylim(0, 105)
        ax.set_ylabel("%", fontsize=8)
        ax.tick_params(axis="x", labelsize=7, rotation=30)
        ax.tick_params(axis="y", labelsize=7)
        ax.grid(True, axis="y", alpha=0.3)
        for bar, pct in zip(bars, grp_df["group_advance_pct"], strict=True):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 1,
                f"{pct*100:.0f}",
                ha="center",
                va="bottom",
                fontsize=6,
            )

    # Hide any unused axes
    for j in range(len(groups), n_rows * n_cols):
        axes[j // n_cols][j % n_cols].set_visible(False)

    fig.tight_layout()
    path = config.CHART_DIR / "wc2026_group_advance.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def _df_to_markdown(
    df: pd.DataFrame,
    pct_cols: set[str] | None = None,
) -> str:
    """Minimal Markdown table formatter; renders pct columns as e.g. 34.5%."""
    pct_cols = pct_cols or set()
    cols = [str(c) for c in df.columns]
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    rows_md = []
    for row in df.itertuples(index=False):
        cells = []
        for col, val in zip(cols, row, strict=True):
            if pd.isna(val):
                cells.append("")
            elif col in pct_cols:
                cells.append(f"{float(val)*100:.1f}%")
            else:
                cells.append(str(val))
        rows_md.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, sep, *rows_md])

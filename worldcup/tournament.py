"""2026 FIFA World Cup group-stage simulation and knockout bracket.

Public API
----------
simulate_tournament(params, n_sims, rng_seed) -> pd.DataFrame
    Full Monte Carlo: group stage + R32 → Final.
    Returns per-team qualification / deep-run / champion probabilities.

load_fixtures() -> dict
    Load the bundled 2026 WC fixture data (groups, match schedule, host venues).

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
from pathlib import Path

import numpy as np
import pandas as pd

from .models import DCParams

log = logging.getLogger(__name__)

# ── Fixture data ──────────────────────────────────────────────────────────────
FIXTURES_PATH = Path(__file__).parent / "wc2026_fixtures.json"

# ── Team name aliases: 2026 FIFA draw name → martj42 dataset English name ─────
DRAW_TO_MODEL: dict[str, str] = {
    "Korea Republic": "South Korea",
    "Türkiye": "Turkey",
    "Côte d'Ivoire": "Ivory Coast",
    "Cabo Verde": "Cape Verde",
    "Czechia": "Czech Republic",
}


def load_fixtures() -> dict:
    """Load the bundled 2026 WC group draw and match schedule from JSON."""
    return json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))


def _dc_name(team: str, known: set[str]) -> str | None:
    """Return the DC model's name for *team*, or ``None`` if absent."""
    if team in known:
        return team
    mapped = DRAW_TO_MODEL.get(team)
    if mapped and mapped in known:
        return mapped
    return None


def _is_neutral(home_team: str, venue: str, host_venues: dict) -> bool:
    """Return ``False`` (home advantage) only when a host nation plays in their
    own venue.  Every other match is neutral ground — the 2026 WC is tri-hosted.
    """
    return venue not in host_venues.get(home_team, [])


# ── Expected-goals computation ────────────────────────────────────────────────

def _expected_goals(
    params: DCParams,
    home: str,
    away: str,
    neutral: bool,
) -> tuple[float, float]:
    """Return *(λ_home, μ_away)* using DC model params.

    Teams absent from the model get attack=0 and defense=0, giving ≈1.0 expected goals each
    against one another. That is below the average rated team, not equal to it: teams that
    never scored pull zero down (see ``scorecard.load_model_params``).
    """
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
    mu  = math.exp(a_atk - h_def)
    return lam, mu


def _sample_score(lam: float, mu: float, rng: np.random.Generator) -> tuple[int, int]:
    """Draw a match scoreline from independent Poisson distributions."""
    return int(rng.poisson(lam)), int(rng.poisson(mu))


# ── Group-stage simulation ────────────────────────────────────────────────────

def _simulate_group(
    params: DCParams,
    teams: list[str],
    matches: list[dict],
    host_venues: dict,
    rng: np.random.Generator,
) -> list[dict]:
    """Simulate one group's round-robin; return standings sorted 1st–4th.

    Each row: ``{team, pts, gf, ga, gd, won, drawn, lost}``.

    Tiebreakers (in order): points → goal-difference → goals-scored →
    head-to-head points → head-to-head goal-difference → random draw.
    """
    stats: dict[str, dict] = {
        t: {"pts": 0, "gf": 0, "ga": 0, "won": 0, "drawn": 0, "lost": 0}
        for t in teams
    }
    h2h: dict[str, dict[str, dict]] = {
        t: {u: {"pts": 0, "gd": 0} for u in teams} for t in teams
    }

    for m in matches:
        h, a = m["home"], m["away"]
        neutral = _is_neutral(h, m.get("venue", ""), host_venues)
        lam, mu = _expected_goals(params, h, a, neutral)
        hg, ag  = _sample_score(lam, mu, rng)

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

    rows = [{"team": t, **s, "gd": s["gf"] - s["ga"]} for t, s in stats.items()]
    noise = rng.random(len(rows))

    def _sort_key(idx_row: tuple[int, dict]) -> tuple:
        idx, r = idx_row
        t = r["team"]
        return (
            r["pts"], r["gd"], r["gf"],
            sum(h2h[t][u]["pts"] for u in teams if u != t),
            sum(h2h[t][u]["gd"]  for u in teams if u != t),
            noise[idx],
        )

    indexed = sorted(enumerate(rows), key=_sort_key, reverse=True)
    return [r for _, r in indexed]


# ── Third-place team selection ────────────────────────────────────────────────

def _pick_best_thirds(thirds: list[dict], rng: np.random.Generator) -> list[str]:
    """Return the 8 best third-place finishers from 12 groups.

    Ranking: points → goal-difference → goals-scored → random tiebreak.
    """
    noise = rng.random(len(thirds))
    ranked = sorted(
        enumerate(thirds),
        key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"], noise[x[0]]),
        reverse=True,
    )
    return [r["team"] for _, r in ranked[:8]]


# ── Knockout-round simulation ─────────────────────────────────────────────────

def _ko_winner(
    params: DCParams,
    team_a: str,
    team_b: str,
    rng: np.random.Generator,
) -> str:
    """Simulate one knockout match; drawn 90-min result → 50/50 coin-flip."""
    lam, mu = _expected_goals(params, team_a, team_b, neutral=True)
    hg, ag  = _sample_score(lam, mu, rng)
    if hg > ag:
        return team_a
    if ag > hg:
        return team_b
    return team_a if rng.random() < 0.5 else team_b


def _build_knockout_bracket(
    all_standings: dict[str, list[dict]],
    best_thirds: list[str],
) -> list[str]:
    """Arrange the 32 advancing teams into a seeded single-elimination bracket.

    Seeding:
      1–12  group winners (A1 … L1)
      13–24 group runners-up (A2 … L2)
      25–32 8 best third-place teams

    Bracket positions follow the standard 32-team seeded layout: seeds 1 and 2
    sit on opposite halves and can only meet in the Final.  This approximates
    the official R32 bracket (not yet published by FIFA at draw time).
    """
    groups   = sorted(all_standings.keys())
    seeds    = (
        [all_standings[g][0]["team"] for g in groups]   # 12 winners
        + [all_standings[g][1]["team"] for g in groups]  # 12 runners-up
        + best_thirds                                     #  8 third-place
    )
    _POSITIONS = [
        1, 32, 16, 17,  9, 24,  8, 25,
        5, 28, 12, 21, 13, 20,  4, 29,
        6, 27, 11, 22, 14, 19,  3, 30,
        7, 26, 10, 23, 15, 18,  2, 31,
    ]
    return [seeds[p - 1] for p in _POSITIONS]


# ── Full tournament simulation ────────────────────────────────────────────────

def simulate_tournament(
    params: DCParams,
    n_sims: int = 10_000,
    rng_seed: int | None = 42,
) -> pd.DataFrame:
    """Monte Carlo simulation of the 2026 FIFA World Cup.

    Simulates all 72 group-stage matches per run with full tiebreaker logic,
    selects the 32 advancing teams (top 2 per group + 8 best thirds), then
    runs a seeded 5-round knockout bracket (R32 → R16 → QF → SF → Final).
    Draws resolved 50/50 (penalty-shootout coin-flip).

    Returns a DataFrame sorted by *champion_pct* with columns:
    ``team, group, group_advance_pct, r16_pct, qf_pct, sf_pct, final_pct,
    champion_pct``.
    """
    fixtures    = load_fixtures()
    groups_map  = fixtures["groups"]          # {A: [t1,…], …}
    host_venues = fixtures["host_venues"]

    group_matches: dict[str, list[dict]] = {}
    for m in fixtures["matches"]:
        group_matches.setdefault(m["group"], []).append(m)

    team_group = {t: g for g, ts in groups_map.items() for t in ts}
    all_teams  = list(team_group.keys())

    known   = set(params["teams"])
    missing = sorted(t for t in all_teams if _dc_name(t, known) is None)
    if missing:
        log.info(
            "  forecast  %d teams use DC fallback (no WC finals history): %s",
            len(missing), ", ".join(missing),
        )

    counts: dict[str, dict[str, int]] = {
        t: {"advance": 0, "r16": 0, "qf": 0, "sf": 0, "final": 0, "champion": 0}
        for t in all_teams
    }
    rng = np.random.default_rng(rng_seed)

    for _ in range(n_sims):
        # Group stage
        all_standings: dict[str, list[dict]] = {
            grp: _simulate_group(params, teams, group_matches[grp], host_venues, rng)
            for grp, teams in groups_map.items()
        }

        # Identify 32 qualifiers
        thirds: list[dict] = []
        for standings in all_standings.values():
            counts[standings[0]["team"]]["advance"] += 1
            counts[standings[1]["team"]]["advance"] += 1
            thirds.append(standings[2])

        best_thirds = _pick_best_thirds(thirds, rng)
        for t in best_thirds:
            counts[t]["advance"] += 1

        # Knockout: R32(32→16) R16(16→8) QF(8→4) SF(4→2) then Final
        pool = list(_build_knockout_bracket(all_standings, best_thirds))
        for round_key in ("r16", "qf", "sf", "final"):
            pool = [_ko_winner(params, pool[i], pool[i + 1], rng)
                    for i in range(0, len(pool), 2)]
            for t in pool:
                counts[t][round_key] += 1

        assert len(pool) == 2
        champion = _ko_winner(params, pool[0], pool[1], rng)
        counts[champion]["champion"] += 1

    rows = [
        {
            "team":              t,
            "group":             team_group[t],
            "group_advance_pct": counts[t]["advance"]  / n_sims,
            "r16_pct":           counts[t]["r16"]      / n_sims,
            "qf_pct":            counts[t]["qf"]       / n_sims,
            "sf_pct":            counts[t]["sf"]       / n_sims,
            "final_pct":         counts[t]["final"]    / n_sims,
            "champion_pct":      counts[t]["champion"] / n_sims,
        }
        for t in all_teams
    ]
    return (
        pd.DataFrame(rows)
        .sort_values("champion_pct", ascending=False)
        .reset_index(drop=True)
    )

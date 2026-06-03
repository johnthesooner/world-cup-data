"""Tests for the 2026 WC tournament simulation engine (tournament.py).

The ``dc_db`` and ``dc_params`` fixtures are defined in conftest.py and shared
with test_models.py — no duplication here.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from worldcup.tournament import (
    DRAW_TO_MODEL,
    FIXTURES_PATH,
    _build_knockout_bracket,
    _dc_name,
    _expected_goals,
    _pick_best_thirds,
    _simulate_group,
    simulate_tournament,
)

# ── Alias / name-resolution tests ─────────────────────────────────────────────

def test_draw_to_model_aliases_resolve():
    assert DRAW_TO_MODEL["Korea Republic"] == "South Korea"
    assert DRAW_TO_MODEL["Türkiye"] == "Turkey"
    assert DRAW_TO_MODEL["Côte d'Ivoire"] == "Ivory Coast"
    assert DRAW_TO_MODEL["Cabo Verde"] == "Cape Verde"
    assert DRAW_TO_MODEL["Czechia"] == "Czech Republic"


def test_dc_name_direct_match(dc_params):
    known = set(dc_params["teams"])
    assert _dc_name("Brazil", known) == "Brazil"


def test_dc_name_alias_lookup(dc_params):
    """Korea Republic resolves via alias if South Korea is present."""
    known = set(dc_params["teams"])
    result = _dc_name("Korea Republic", known)
    assert result is None or result == "South Korea"


def test_dc_name_unknown_returns_none(dc_params):
    known = set(dc_params["teams"])
    assert _dc_name("Curaçao", known) is None


# ── Expected-goals tests ───────────────────────────────────────────────────────

def test_expected_goals_neutral_symmetry(dc_params):
    """Swapping home/away on neutral ground swaps λ and μ."""
    lam,  mu  = _expected_goals(dc_params, "Brazil",  "Germany", neutral=True)
    lam2, mu2 = _expected_goals(dc_params, "Germany", "Brazil",  neutral=True)
    assert abs(lam - mu2) < 1e-9 and abs(mu - lam2) < 1e-9


def test_expected_goals_home_advantage(dc_params):
    """Home (non-neutral) gives higher λ than neutral."""
    lam_home, _ = _expected_goals(dc_params, "Brazil", "Germany", neutral=False)
    lam_neut, _ = _expected_goals(dc_params, "Brazil", "Germany", neutral=True)
    assert lam_home >= lam_neut


def test_expected_goals_unknown_team_fallback(dc_params):
    """Teams not in the model get global-mean params → λ ≈ μ ≈ 1.0."""
    lam, mu = _expected_goals(dc_params, "Curaçao", "Haiti", neutral=True)
    assert abs(lam - 1.0) < 0.5 and abs(mu - 1.0) < 0.5


# ── Group simulation tests ────────────────────────────────────────────────────

_GROUP_TEAMS   = ["Brazil", "Germany", "France", "Argentina"]
_GROUP_MATCHES = [
    {"home": "Brazil",    "away": "Germany",   "venue": "MetLife Stadium"},
    {"home": "France",    "away": "Argentina", "venue": "MetLife Stadium"},
    {"home": "Brazil",    "away": "France",    "venue": "MetLife Stadium"},
    {"home": "Germany",   "away": "Argentina", "venue": "MetLife Stadium"},
    {"home": "Brazil",    "away": "Argentina", "venue": "MetLife Stadium"},
    {"home": "Germany",   "away": "France",    "venue": "MetLife Stadium"},
]
_HOST_VENUES: dict = {}


def test_simulate_group_returns_four_teams(dc_params):
    rng       = np.random.default_rng(0)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    assert len(standings) == 4
    assert {r["team"] for r in standings} == set(_GROUP_TEAMS)


def test_simulate_group_points_sum_correct(dc_params):
    """6 matches → total pts between 12 (all draws) and 18 (all decisive)."""
    rng       = np.random.default_rng(1)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    assert 12 <= sum(r["pts"] for r in standings) <= 18


def test_simulate_group_goals_balance(dc_params):
    """Σ goals_for == Σ goals_against (zero-sum)."""
    rng       = np.random.default_rng(2)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    assert sum(r["gf"] for r in standings) == sum(r["ga"] for r in standings)


# ── Best-thirds selection ─────────────────────────────────────────────────────

def test_pick_best_thirds_selects_eight():
    thirds = [{"team": f"T{i}", "pts": i % 4, "gf": i, "ga": 0, "gd": i}
              for i in range(12)]
    result = _pick_best_thirds(thirds, np.random.default_rng(0))
    assert len(result) == 8


def test_pick_best_thirds_best_pts_first():
    thirds = [
        {"team": "Strong", "pts": 9, "gf": 6, "ga": 0, "gd": 6},
        *[{"team": f"Weak{i}", "pts": 0, "gf": 0, "ga": 3, "gd": -3} for i in range(11)],
    ]
    assert "Strong" in _pick_best_thirds(thirds, np.random.default_rng(0))


# ── Knockout bracket tests ────────────────────────────────────────────────────

def _make_standings(teams_by_group: dict[str, list[str]]) -> dict[str, list[dict]]:
    return {
        g: [
            {"team": t, "pts": len(ts) - i, "gf": len(ts) - i,
             "ga": i, "gd": len(ts) - 2 * i}
            for i, t in enumerate(ts)
        ]
        for g, ts in teams_by_group.items()
    }


def test_bracket_produces_32_distinct_teams():
    groups    = {chr(65 + i): [f"T{i}{j}" for j in range(4)] for i in range(12)}
    standings = _make_standings(groups)
    thirds    = [standings[g][2] for g in sorted(standings)]
    rng    = np.random.default_rng(0)
    thirds = _pick_best_thirds(thirds, rng)
    bracket = _build_knockout_bracket(standings, thirds)
    assert len(bracket) == 32
    assert len(set(bracket)) == 32


def test_bracket_seed1_and_seed2_on_opposite_halves():
    """Top two seeds must be in opposite halves so they can only meet in the Final."""
    groups    = {chr(65 + i): [f"T{i}{j}" for j in range(4)] for i in range(12)}
    standings = _make_standings(groups)
    thirds    = [standings[g][2] for g in sorted(standings)]
    rng       = np.random.default_rng(0)
    bracket   = _build_knockout_bracket(standings, _pick_best_thirds(thirds, rng))
    s1 = bracket.index("T00")
    s2 = bracket.index("T10")
    assert (s1 < 16) != (s2 < 16)


# ── Full tournament simulation tests ─────────────────────────────────────────

def test_simulate_tournament_returns_all_48_teams(dc_params):
    df       = simulate_tournament(dc_params, n_sims=200, rng_seed=0)
    fixtures = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    expected = {t for ts in fixtures["groups"].values() for t in ts}
    assert len(df) == 48
    assert set(df["team"]) == expected


def test_simulate_tournament_champion_probs_sum_to_one(dc_params):
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=1)
    assert abs(df["champion_pct"].sum() - 1.0) < 1e-6


def test_simulate_tournament_advance_probs_sum_to_32(dc_params):
    """32 teams advance per simulation → expected total = 32."""
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=2)
    assert abs(df["group_advance_pct"].sum() - 32.0) < 0.01


def test_simulate_tournament_monotonic_survival(dc_params):
    """advance_pct ≥ r16_pct ≥ qf_pct ≥ sf_pct ≥ final_pct ≥ champion_pct."""
    df   = simulate_tournament(dc_params, n_sims=200, rng_seed=3)
    cols = ["group_advance_pct", "r16_pct", "qf_pct", "sf_pct", "final_pct", "champion_pct"]
    for a, b in zip(cols, cols[1:], strict=False):
        assert (df[a] >= df[b] - 1e-9).all(), f"Monotonicity violated: {a} < {b}"


def test_simulate_tournament_seed_reproducible(dc_params):
    df1 = simulate_tournament(dc_params, n_sims=100, rng_seed=77)
    df2 = simulate_tournament(dc_params, n_sims=100, rng_seed=77)
    pd.testing.assert_frame_equal(df1, df2)

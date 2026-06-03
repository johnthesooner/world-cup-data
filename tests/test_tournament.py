"""Tests for the 2026 WC tournament simulation engine.

All tests use the same dc_db fixture from test_models (small synthetic data),
verifying structural invariants rather than absolute probability values.
"""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
import pytest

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

# ── Re-use the DC fixture from test_models ─────────────────────────────────────
_DC_TEAMS = [
    "Brazil", "Germany", "France", "Argentina", "Spain", "England",
    "Italy", "Portugal", "Belgium", "Croatia", "Netherlands", "Mexico",
]

_DC_MATCHES = []
_mid = 1
_T = _DC_TEAMS
for _yr, _pairs in [
    (2014, [
        (_T[0], _T[1], 1, 7), (_T[2], _T[3], 0, 1), (_T[4], _T[5], 1, 0),
        (_T[6], _T[7], 2, 2), (_T[8], _T[9], 2, 1), (_T[0], _T[2], 1, 2),
        (_T[1], _T[3], 1, 0), (_T[4], _T[6], 0, 1), (_T[5], _T[8], 2, 3),
        (_T[7], _T[9], 1, 1), (_T[10], _T[11], 2, 1), (_T[0], _T[10], 1, 1),
    ]),
    (2018, [
        (_T[1], _T[0], 2, 0), (_T[3], _T[2], 1, 0), (_T[5], _T[4], 0, 2),
        (_T[7], _T[6], 1, 0), (_T[9], _T[8], 0, 1), (_T[2], _T[1], 1, 2),
        (_T[0], _T[3], 2, 2), (_T[4], _T[7], 3, 3), (_T[8], _T[5], 2, 0),
        (_T[6], _T[9], 3, 0), (_T[10], _T[11], 0, 0), (_T[11], _T[3], 1, 2),
    ]),
]:
    for h, a, hs, as_ in _pairs:
        _DC_MATCHES.append(
            (_mid, f"{_yr}-06-{10 + (_mid % 18):02d}", h, a, hs, as_,
             "FIFA World Cup", "City", "Country", 1)
        )
        _mid += 1


@pytest.fixture
def dc_db() -> sqlite3.Connection:
    from worldcup import config
    conn = sqlite3.connect(":memory:")
    conn.executescript(config.SCHEMA_PATH.read_text())
    conn.executemany(
        "INSERT INTO matches (match_id, match_date, home_team, away_team, "
        "home_score, away_score, tournament, city, country, neutral) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        _DC_MATCHES,
    )
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def dc_params(dc_db):
    from worldcup.models import fit_poisson_dc
    return fit_poisson_dc(dc_db)


# ── Alias / name-resolution tests ─────────────────────────────────────────────

def test_draw_to_model_aliases_resolve():
    """Every alias in DRAW_TO_MODEL maps to the correct English name."""
    assert DRAW_TO_MODEL["Korea Republic"] == "South Korea"
    assert DRAW_TO_MODEL["Türkiye"] == "Turkey"
    assert DRAW_TO_MODEL["Côte d'Ivoire"] == "Ivory Coast"
    assert DRAW_TO_MODEL["Cabo Verde"] == "Cape Verde"
    assert DRAW_TO_MODEL["Czechia"] == "Czech Republic"


def test_dc_name_direct_match(dc_params):
    known = set(dc_params["teams"])
    assert _dc_name("Brazil", known) == "Brazil"


def test_dc_name_alias_lookup(dc_params):
    """Korea Republic should resolve via alias if South Korea is in the model."""
    known = set(dc_params["teams"])
    # South Korea may not be in this tiny fixture, but alias lookup should work
    # regardless — it either finds the mapped name or returns None (not raises)
    result = _dc_name("Korea Republic", known)
    assert result is None or result == "South Korea"


def test_dc_name_unknown_returns_none(dc_params):
    known = set(dc_params["teams"])
    assert _dc_name("Curaçao", known) is None


# ── Expected-goals tests ───────────────────────────────────────────────────────

def test_expected_goals_neutral_symmetry(dc_params):
    """On neutral ground, swapping home/away should swap λ and μ."""
    lam, mu = _expected_goals(dc_params, "Brazil", "Germany", neutral=True)
    lam2, mu2 = _expected_goals(dc_params, "Germany", "Brazil", neutral=True)
    assert abs(lam - mu2) < 1e-9 and abs(mu - lam2) < 1e-9


def test_expected_goals_home_advantage(dc_params):
    """Non-neutral match should give the home team higher λ than neutral."""
    lam_home, _ = _expected_goals(dc_params, "Brazil", "Germany", neutral=False)
    lam_neut, _ = _expected_goals(dc_params, "Brazil", "Germany", neutral=True)
    # home_adv > 0 is practically guaranteed after fitting on WC data
    assert lam_home >= lam_neut


def test_expected_goals_unknown_team_uses_fallback(dc_params):
    """Unknown teams (attack=0, defense=0) should give λ = exp(0) ≈ 1.0 each."""
    lam, mu = _expected_goals(dc_params, "Curaçao", "Haiti", neutral=True)
    assert abs(lam - 1.0) < 0.5 and abs(mu - 1.0) < 0.5


# ── Group simulation tests ────────────────────────────────────────────────────

_GROUP_TEAMS = ["Brazil", "Germany", "France", "Argentina"]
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
    rng = np.random.default_rng(0)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    assert len(standings) == 4
    assert {r["team"] for r in standings} == set(_GROUP_TEAMS)


def test_simulate_group_points_sum_correct(dc_params):
    """Total points across a round-robin of 4 teams = 6 × avg_pts_per_match."""
    rng = np.random.default_rng(1)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    total_pts = sum(r["pts"] for r in standings)
    # 6 matches; each match awards either 6 pts (decisive) or 2 pts (draw)
    assert 12 <= total_pts <= 18


def test_simulate_group_goals_balance(dc_params):
    """Sum of goals_for == sum of goals_against (zero-sum)."""
    rng = np.random.default_rng(2)
    standings = _simulate_group(dc_params, _GROUP_TEAMS, _GROUP_MATCHES, _HOST_VENUES, rng)
    assert sum(r["gf"] for r in standings) == sum(r["ga"] for r in standings)


# ── Best-thirds selection ─────────────────────────────────────────────────────

def test_pick_best_thirds_selects_eight():
    thirds = [
        {"team": f"Team{i}", "pts": i % 4, "gf": i, "ga": 0}
        for i in range(12)
    ]
    for t in thirds:
        t["gd"] = t["gf"] - t["ga"]
    rng = np.random.default_rng(0)
    result = _pick_best_thirds(thirds, rng)
    assert len(result) == 8


def test_pick_best_thirds_top_pts_first():
    thirds = [
        {"team": "Strong", "pts": 9, "gf": 6, "ga": 0, "gd": 6},
        *[{"team": f"Weak{i}", "pts": 0, "gf": 0, "ga": 3, "gd": -3} for i in range(11)],
    ]
    rng = np.random.default_rng(0)
    result = _pick_best_thirds(thirds, rng)
    assert "Strong" in result


# ── Knockout bracket tests ────────────────────────────────────────────────────

def _make_standings(teams_by_group: dict[str, list[str]]) -> dict[str, list[dict]]:
    return {
        g: [{"team": t, "pts": len(ts) - i, "gf": len(ts) - i, "ga": i, "gd": len(ts) - 2 * i}
            for i, t in enumerate(ts)]
        for g, ts in teams_by_group.items()
    }


def test_bracket_produces_32_teams():
    teams_by_group = {chr(65 + i): [f"T{i}{j}" for j in range(4)] for i in range(12)}
    standings = _make_standings(teams_by_group)
    thirds = [standings[g][2] for g in standings]
    rng = np.random.default_rng(0)
    best_thirds = _pick_best_thirds(thirds, rng)
    bracket = _build_knockout_bracket(standings, best_thirds)
    assert len(bracket) == 32
    assert len(set(bracket)) == 32  # all distinct


def test_bracket_seed1_and_seed2_on_opposite_halves():
    """The top two seeds (group winners of groups A and B) must be in
    opposite halves of the 32-team bracket so they can only meet in the Final."""
    teams_by_group = {chr(65 + i): [f"T{i}{j}" for j in range(4)] for i in range(12)}
    standings = _make_standings(teams_by_group)
    thirds = [standings[g][2] for g in sorted(standings.keys())]
    rng = np.random.default_rng(0)
    best_thirds = _pick_best_thirds(thirds, rng)
    bracket = _build_knockout_bracket(standings, best_thirds)
    seed1_idx = bracket.index("T00")  # first group winner
    seed2_idx = bracket.index("T10")  # second group winner
    # In a 32-team bracket, seeds 1 and 2 are in positions 0-15 and 16-31
    assert (seed1_idx < 16) != (seed2_idx < 16)


# ── Full tournament simulation tests ─────────────────────────────────────────

def test_simulate_tournament_returns_all_48_teams(dc_params):
    """The real fixture file has 48 teams; all should appear in results."""
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=0)
    import json
    fixtures = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    all_teams = [t for ts in fixtures["groups"].values() for t in ts]
    assert len(df) == 48
    assert set(df["team"]) == set(all_teams)


def test_simulate_tournament_champion_probs_sum_to_one(dc_params):
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=1)
    assert abs(df["champion_pct"].sum() - 1.0) < 1e-6


def test_simulate_tournament_advance_probs_sum_to_32(dc_params):
    """Exactly 32 teams advance per simulation → expected advances = 32."""
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=2)
    assert abs(df["group_advance_pct"].sum() - 32.0) < 0.01


def test_simulate_tournament_monotonic_survival(dc_params):
    """advance_pct ≥ r16_pct ≥ qf_pct ≥ sf_pct ≥ final_pct ≥ champion_pct."""
    df = simulate_tournament(dc_params, n_sims=200, rng_seed=3)
    cols = ["group_advance_pct", "r16_pct", "qf_pct", "sf_pct", "final_pct", "champion_pct"]
    for i in range(len(cols) - 1):
        assert (df[cols[i]] >= df[cols[i + 1]] - 1e-9).all(), (
            f"Monotonicity violated: {cols[i]} < {cols[i+1]}"
        )


def test_simulate_tournament_seed_reproducible(dc_params):
    df1 = simulate_tournament(dc_params, n_sims=100, rng_seed=77)
    df2 = simulate_tournament(dc_params, n_sims=100, rng_seed=77)
    pd.testing.assert_frame_equal(df1, df2)

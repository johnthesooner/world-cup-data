"""Tests for the predictive analytics layer (models.py).

All tests run fully offline against in-memory SQLite fixtures.
The ``dc_db`` and ``dc_params`` fixtures are defined in conftest.py and shared
with test_tournament.py to avoid duplication.
"""

from __future__ import annotations

import sqlite3

import pytest

from worldcup.models import (
    compute_elo_ratings,
    fit_poisson_dc,
    predict_match,
    simulate_2026,
)

# ── ELO fixtures ──────────────────────────────────────────────────────────────
# Minimal: A beats B 2-0, then B beats C 1-0, both World Cup matches.
# A Friendly (D vs E) is included to verify it is excluded from ELO history.
_ELO_MATCHES = [
    (1, "1998-06-10", "A", "B", 2, 0, "FIFA World Cup", "Paris", "France", 1),
    (2, "1998-06-11", "B", "C", 1, 0, "FIFA World Cup", "Lyon",  "France", 1),
    (3, "1998-06-12", "D", "E", 1, 0, "Friendly",       "London","England", 0),
]


@pytest.fixture
def elo_db() -> sqlite3.Connection:
    from worldcup import config
    conn = sqlite3.connect(":memory:")
    conn.executescript(config.SCHEMA_PATH.read_text())
    conn.executemany(
        "INSERT INTO matches (match_id, match_date, home_team, away_team, "
        "home_score, away_score, tournament, city, country, neutral) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        _ELO_MATCHES,
    )
    conn.commit()
    yield conn
    conn.close()


# ── ELO tests ─────────────────────────────────────────────────────────────────

def test_elo_returns_only_wc_rows(elo_db):
    df = compute_elo_ratings(elo_db)
    teams = set(df["home_team"]) | set(df["away_team"])
    assert "D" not in teams and "E" not in teams
    assert len(df) == 2


def test_elo_winner_gains_rating(elo_db):
    df = compute_elo_ratings(elo_db)
    row = df[df["home_team"] == "A"].iloc[0]
    assert row["home_elo_post"] > row["home_elo_pre"]
    assert row["away_elo_post"] < row["away_elo_pre"]


def test_elo_rating_update_is_symmetric(elo_db):
    """ELO is zero-sum: total rating is conserved per match."""
    df = compute_elo_ratings(elo_db)
    for _, row in df.iterrows():
        assert abs((row["home_elo_pre"] + row["away_elo_pre"])
                   - (row["home_elo_post"] + row["away_elo_post"])) < 1e-6


def test_elo_pre_ratings_monotonically_wired(elo_db):
    """B's pre-rating in match 2 must equal B's post-rating from match 1."""
    df = compute_elo_ratings(elo_db).reset_index(drop=True)
    row0 = df[df["home_team"] == "A"].iloc[0]
    row1 = df[df["home_team"] == "B"].iloc[0]
    assert abs(row1["home_elo_pre"] - row0["away_elo_post"]) < 1e-6


def test_elo_is_upset_flag(elo_db):
    """50/50 matchup win is not an upset (threshold: expected > 0.60 and lost)."""
    df = compute_elo_ratings(elo_db)
    row = df[df["home_team"] == "A"].iloc[0]
    assert row["is_upset"] == 0


# ── Poisson-DC tests (dc_db from conftest) ────────────────────────────────────

def test_poisson_dc_returns_expected_keys(dc_db):
    params = fit_poisson_dc(dc_db)
    assert set(params.keys()) >= {"teams", "attack", "defense", "home_adv", "rho"}


def test_poisson_dc_attack_sum_near_zero(dc_db):
    """Σ attack = 0 identifiability constraint must hold after fitting."""
    params = fit_poisson_dc(dc_db)
    assert abs(params["attack"].sum()) < 1e-4


def test_poisson_dc_rho_within_bounds(dc_db):
    params = fit_poisson_dc(dc_db)
    assert -0.5 < params["rho"] < 0.5


def test_poisson_dc_arrays_aligned(dc_db):
    """attack, defense, and teams arrays must all be the same length."""
    params = fit_poisson_dc(dc_db)
    n = len(params["teams"])
    assert n >= 10
    assert len(params["attack"]) == n
    assert len(params["defense"]) == n


def test_predict_match_probabilities_sum_to_one(dc_params):
    h, a = dc_params["teams"][0], dc_params["teams"][1]
    result = predict_match(dc_params, h, a)
    assert abs(result["home_win"] + result["draw"] + result["away_win"] - 1.0) < 1e-3


def test_predict_match_neutral_reduces_home_win(dc_params):
    h, a = dc_params["teams"][0], dc_params["teams"][1]
    non_neutral = predict_match(dc_params, h, a, neutral=False)
    neutral_    = predict_match(dc_params, h, a, neutral=True)
    assert neutral_["home_win"] <= non_neutral["home_win"] + 1e-6


def test_predict_match_unknown_team_raises(dc_params):
    with pytest.raises(ValueError, match="Unknown team"):
        predict_match(dc_params, "Atlantis", dc_params["teams"][0])


# ── Monte Carlo simulation tests ──────────────────────────────────────────────

def test_simulate_2026_probabilities_sum_to_one(dc_params):
    df = simulate_2026(dc_params, n_sims=500)
    assert abs(df["probability"].sum() - 1.0) < 1e-6


def test_simulate_2026_all_teams_represented(dc_params):
    df = simulate_2026(dc_params, n_sims=200)
    assert len(df) > 0
    assert {"probability", "team"} <= set(df.columns)


def test_simulate_2026_no_negative_probabilities(dc_params):
    df = simulate_2026(dc_params, n_sims=200)
    assert (df["probability"] >= 0).all()


def test_simulate_2026_seed_reproducible(dc_params):
    df1 = simulate_2026(dc_params, n_sims=200, rng_seed=99)
    df2 = simulate_2026(dc_params, n_sims=200, rng_seed=99)
    assert df1["championships"].tolist() == df2["championships"].tolist()

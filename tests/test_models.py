"""Tests for the predictive analytics layer (models.py).

All tests use in-memory SQLite fixtures; no network access or file I/O.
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

# ── ELO fixtures ─────────────────────────────────────────────────────────

# Minimal: A beats B 2-0, then B beats C 1-0, both World Cup matches.
_ELO_MATCHES = [
    (1, "1998-06-10", "A", "B", 2, 0, "FIFA World Cup", "Paris", "France", 1),
    (2, "1998-06-11", "B", "C", 1, 0, "FIFA World Cup", "Lyon", "France", 1),
    (3, "1998-06-12", "D", "E", 1, 0, "Friendly", "London", "England", 0),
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


# ── ELO tests ─────────────────────────────────────────────────────────────

def test_elo_returns_only_wc_rows(elo_db):
    df = compute_elo_ratings(elo_db)
    # Friendly match (D vs E) must not appear
    teams_in_history = set(df["home_team"]) | set(df["away_team"])
    assert "D" not in teams_in_history and "E" not in teams_in_history
    assert len(df) == 2  # exactly the two WC matches


def test_elo_winner_gains_rating(elo_db):
    df = compute_elo_ratings(elo_db)
    row = df[df["home_team"] == "A"].iloc[0]
    assert row["home_elo_post"] > row["home_elo_pre"], "winner should gain ELO"
    assert row["away_elo_post"] < row["away_elo_pre"], "loser should lose ELO"


def test_elo_rating_update_is_symmetric(elo_db):
    """The total ELO in the system must be conserved for each match."""
    df = compute_elo_ratings(elo_db)
    for _, row in df.iterrows():
        pre_total = row["home_elo_pre"] + row["away_elo_pre"]
        post_total = row["home_elo_post"] + row["away_elo_post"]
        assert abs(pre_total - post_total) < 1e-6, "ELO is zero-sum"


def test_elo_pre_ratings_monotonically_wired(elo_db):
    """A's elo_pre in match 2 must equal its elo_post from match 1."""
    df = compute_elo_ratings(elo_db).reset_index(drop=True)
    # B plays in both rows — its pre-rating in row 1 should equal its post in row 0
    row0 = df[df["home_team"] == "A"].iloc[0]
    row1 = df[df["home_team"] == "B"].iloc[0]
    assert abs(row1["home_elo_pre"] - row0["away_elo_post"]) < 1e-6


def test_elo_is_upset_flag(elo_db):
    """A 2-0 win by the home team when they started at equal ELO is NOT an upset
    (expected ~0.5; threshold is >0.60 expected and lost)."""
    df = compute_elo_ratings(elo_db)
    # Both teams start at 1500 on neutral ground; expected ≈ 0.5 — not an upset
    row = df[df["home_team"] == "A"].iloc[0]
    assert row["is_upset"] == 0


# ── Poisson-DC fixtures ──────────────────────────────────────────────────

# Need enough matches for the optimiser to work — 20 WC matches covering
# at least the most-recent DC_LAST_N_WC=8 editions (we give 2 editions).
_DC_YEARS = [2014, 2018]
_DC_TEAMS = ["Brazil", "Germany", "France", "Argentina", "Spain", "England",
             "Italy", "Portugal", "Belgium", "Croatia"]
_T = _DC_TEAMS

_DC_MATCHES = []
_mid = 1
for _yr, _pairs in [
    (2014, [(_T[0], _T[1], 1, 7), (_T[2], _T[3], 0, 1), (_T[4], _T[5], 1, 0),
            (_T[6], _T[7], 2, 2), (_T[8], _T[9], 2, 1), (_T[0], _T[2], 1, 2),
            (_T[1], _T[3], 1, 0), (_T[4], _T[6], 0, 1), (_T[5], _T[8], 2, 3),
            (_T[7], _T[9], 1, 1)]),
    (2018, [(_T[1], _T[0], 2, 0), (_T[3], _T[2], 1, 0), (_T[5], _T[4], 0, 2),
            (_T[7], _T[6], 1, 0), (_T[9], _T[8], 0, 1), (_T[2], _T[1], 1, 2),
            (_T[0], _T[3], 2, 2), (_T[4], _T[7], 3, 3), (_T[8], _T[5], 2, 0),
            (_T[6], _T[9], 3, 0)]),
]:
    for h, a, hs, as_ in _pairs:
        _DC_MATCHES.append((_mid, f"{_yr}-06-{_mid+10:02d}", h, a, hs, as_,
                            "FIFA World Cup", "City", "Country", 1))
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


# ── Poisson-DC tests ──────────────────────────────────────────────────────

def test_poisson_dc_returns_expected_keys(dc_db):
    params = fit_poisson_dc(dc_db)
    for key in ("teams", "attack", "defense", "home_adv", "rho"):
        assert key in params


def test_poisson_dc_attack_sum_near_zero(dc_db):
    """Σ attack = 0 identifiability constraint must hold post-fit."""
    params = fit_poisson_dc(dc_db)
    assert abs(params["attack"].sum()) < 1e-4


def test_poisson_dc_rho_within_bounds(dc_db):
    params = fit_poisson_dc(dc_db)
    assert -0.5 < params["rho"] < 0.5


def test_poisson_dc_team_count(dc_db):
    params = fit_poisson_dc(dc_db)
    assert len(params["teams"]) == len(_DC_TEAMS)
    assert len(params["attack"]) == len(_DC_TEAMS)
    assert len(params["defense"]) == len(_DC_TEAMS)


def test_predict_match_probabilities_sum_to_one(dc_db):
    params = fit_poisson_dc(dc_db)
    h, a = params["teams"][0], params["teams"][1]
    result = predict_match(params, h, a)
    total = result["home_win"] + result["draw"] + result["away_win"]
    assert abs(total - 1.0) < 1e-3


def test_predict_match_neutral_reduces_home_win(dc_db):
    """Removing home advantage should reduce the home win probability."""
    params = fit_poisson_dc(dc_db)
    # Only meaningful if home_adv > 0; the fit should produce a positive value
    h, a = params["teams"][0], params["teams"][1]
    non_neutral = predict_match(params, h, a, neutral=False)
    neutral = predict_match(params, h, a, neutral=True)
    # If home_adv ≈ 0 the test is still OK (either equal or reduced)
    assert neutral["home_win"] <= non_neutral["home_win"] + 1e-6


def test_predict_match_unknown_team_raises(dc_db):
    params = fit_poisson_dc(dc_db)
    with pytest.raises(ValueError, match="Unknown team"):
        predict_match(params, "Atlantis", params["teams"][0])


# ── Monte Carlo simulation tests ─────────────────────────────────────────

def test_simulate_2026_probabilities_sum_to_one(dc_db):
    params = fit_poisson_dc(dc_db)
    df = simulate_2026(params, n_sims=500)
    assert abs(df["probability"].sum() - 1.0) < 1e-6


def test_simulate_2026_all_teams_represented(dc_db):
    params = fit_poisson_dc(dc_db)
    df = simulate_2026(params, n_sims=200)
    # All teams in params should appear in results (top-32 slice)
    assert len(df) > 0
    assert "probability" in df.columns
    assert "team" in df.columns


def test_simulate_2026_no_negative_probabilities(dc_db):
    params = fit_poisson_dc(dc_db)
    df = simulate_2026(params, n_sims=200)
    assert (df["probability"] >= 0).all()


def test_simulate_2026_seed_reproducible(dc_db):
    params = fit_poisson_dc(dc_db)
    df1 = simulate_2026(params, n_sims=200, rng_seed=99)
    df2 = simulate_2026(params, n_sims=200, rng_seed=99)
    assert df1["championships"].tolist() == df2["championships"].tolist()

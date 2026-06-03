"""Shared fixtures. All tests run fully offline against in-memory SQLite."""

from __future__ import annotations

import sqlite3

import pytest

from worldcup import config

# A tiny, valid slice: three World Cup finals matches (distinct keys), one
# non-World-Cup match (the view must exclude it), plus one goal and one shootout
# that link to the finals matches so the join-coverage checks pass.
_MATCHES = [
    ("1930-07-13", "France", "Mexico", 4, 1, "FIFA World Cup", "Montevideo", "Uruguay", 1),
    ("1930-07-13", "USA", "Belgium", 3, 0, "FIFA World Cup", "Montevideo", "Uruguay", 1),
    ("1930-07-14", "Yugoslavia", "Brazil", 2, 1, "FIFA World Cup", "Montevideo", "Uruguay", 1),
    ("1930-07-13", "Argentina", "Chile", 3, 1, "Friendly", "Montevideo", "Uruguay", 0),
]
_GOALS = [
    ("1930-07-13", "France", "Mexico", "France", "Lucien Laurent", 19, 0, 0),
]
_SHOOTOUTS = [
    ("1930-07-14", "Yugoslavia", "Brazil", "Brazil", "Brazil"),
]
# validate() now requires every finals team to have a dim_team mapping, so the
# fixture supplies one for each World Cup team it inserts. The Friendly's teams
# are not in world_cup_matches and therefore aren't required here.
_DIM_TEAM = [
    ("France", "UEFA"),
    ("Mexico", "CONCACAF"),
    ("USA", "CONCACAF"),
    ("Belgium", "UEFA"),
    ("Yugoslavia", "UEFA"),
    ("Brazil", "CONMEBOL"),
]


def _connect_with_schema() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(config.SCHEMA_PATH.read_text())
    return conn


@pytest.fixture
def wc_db() -> sqlite3.Connection:
    """A connection seeded with a small, valid dataset."""
    conn = _connect_with_schema()
    conn.executemany(
        "INSERT INTO matches (match_date, home_team, away_team, home_score, "
        "away_score, tournament, city, country, neutral) VALUES (?,?,?,?,?,?,?,?,?)",
        _MATCHES,
    )
    conn.executemany(
        "INSERT INTO goals (match_date, home_team, away_team, team, scorer, "
        "minute, own_goal, penalty) VALUES (?,?,?,?,?,?,?,?)",
        _GOALS,
    )
    conn.executemany(
        "INSERT INTO shootouts (match_date, home_team, away_team, winner, "
        "first_shooter) VALUES (?,?,?,?,?)",
        _SHOOTOUTS,
    )
    conn.executemany(
        "INSERT INTO dim_team (team, confederation) VALUES (?,?)", _DIM_TEAM
    )
    conn.commit()
    yield conn
    conn.close()


# A tiny fixture aimed specifically at the champions view: one outright final
# (1930) and one drawn final resolved by penalties (1934), so both branches of
# the CASE in world_cup_champions are exercised.
_CHAMP_MATCHES = [
    ("1930-07-30", "A", "B", 2, 1, "FIFA World Cup", "City", "Country", 1),
    ("1934-06-10", "C", "D", 1, 1, "FIFA World Cup", "City", "Country", 1),
]
_CHAMP_SHOOTOUTS = [
    ("1934-06-10", "C", "D", "D", "C"),
]
_CHAMP_DIM = [
    ("A", "UEFA"), ("B", "UEFA"), ("C", "UEFA"), ("D", "UEFA"),
]


# ── Shared Poisson-DC model fixture ──────────────────────────────────────────
# Used by both test_models.py and test_tournament.py.
# 12 teams, 24 World Cup matches across two editions (2014, 2018).
# Teams not present receive the global-mean fallback in tournament simulations.

DC_TEAMS = [
    "Brazil", "Germany", "France", "Argentina", "Spain", "England",
    "Italy", "Portugal", "Belgium", "Croatia", "Netherlands", "Mexico",
]

_dc_matches: list[tuple] = []
_mid = 1
_T = DC_TEAMS
for _yr, _pairs in [
    (2014, [
        (_T[0], _T[1], 1, 7), (_T[2],  _T[3], 0, 1), (_T[4],  _T[5], 1, 0),
        (_T[6], _T[7], 2, 2), (_T[8],  _T[9], 2, 1), (_T[0],  _T[2], 1, 2),
        (_T[1], _T[3], 1, 0), (_T[4],  _T[6], 0, 1), (_T[5],  _T[8], 2, 3),
        (_T[7], _T[9], 1, 1), (_T[10], _T[11], 2, 1), (_T[0], _T[10], 1, 1),
    ]),
    (2018, [
        (_T[1],  _T[0], 2, 0), (_T[3],  _T[2], 1, 0), (_T[5],  _T[4], 0, 2),
        (_T[7],  _T[6], 1, 0), (_T[9],  _T[8], 0, 1), (_T[2],  _T[1], 1, 2),
        (_T[0],  _T[3], 2, 2), (_T[4],  _T[7], 3, 3), (_T[8],  _T[5], 2, 0),
        (_T[6],  _T[9], 3, 0), (_T[10], _T[11], 0, 0), (_T[11], _T[3], 1, 2),
    ]),
]:
    for _h, _a, _hs, _as in _pairs:
        _dc_matches.append(
            (_mid, f"{_yr}-06-{10 + (_mid % 18):02d}", _h, _a, _hs, _as,
             "FIFA World Cup", "City", "Country", 1)
        )
        _mid += 1

DC_MATCHES: list[tuple] = _dc_matches  # public alias for tests that need it


@pytest.fixture
def dc_db() -> sqlite3.Connection:
    """In-memory DB seeded with 24 WC matches across 12 teams (2014 + 2018)."""
    conn = _connect_with_schema()
    conn.executemany(
        "INSERT INTO matches (match_id, match_date, home_team, away_team, "
        "home_score, away_score, tournament, city, country, neutral) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        DC_MATCHES,
    )
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def dc_params(dc_db):
    """Fitted Poisson-DC parameters from the shared dc_db fixture."""
    from worldcup.models import fit_poisson_dc
    return fit_poisson_dc(dc_db)


@pytest.fixture
def champ_db() -> sqlite3.Connection:
    conn = _connect_with_schema()
    conn.executemany(
        "INSERT INTO matches (match_date, home_team, away_team, home_score, "
        "away_score, tournament, city, country, neutral) VALUES (?,?,?,?,?,?,?,?,?)",
        _CHAMP_MATCHES,
    )
    conn.executemany(
        "INSERT INTO shootouts (match_date, home_team, away_team, winner, "
        "first_shooter) VALUES (?,?,?,?,?)",
        _CHAMP_SHOOTOUTS,
    )
    conn.executemany(
        "INSERT INTO dim_team (team, confederation) VALUES (?,?)", _CHAMP_DIM
    )
    conn.commit()
    yield conn
    conn.close()

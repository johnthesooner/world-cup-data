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

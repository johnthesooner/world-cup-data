"""Smoke tests for the generative art builders (worldcup/art.py).

Fully offline: every builder runs against an in-memory SQLite fixture and must
write a non-empty file. Also guards the `wc_goals` view's 1:1 join -- the
fan-out trap that silently inflates any naive goals-to-matches count.
"""

from __future__ import annotations

import sqlite3

import pytest

from worldcup import art, config


def _schema_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(config.SCHEMA_PATH.read_text())
    return conn


def test_heartbeat_png_is_written(wc_db, tmp_path):
    out = art.build(out_path=tmp_path / "heartbeat.png", conn=wc_db)
    assert out.exists() and out.stat().st_size > 0


def test_heartbeat_html_embeds_the_goal(wc_db, tmp_path):
    out = art.build_interactive(out_path=tmp_path / "heartbeat.html", conn=wc_db)
    html = out.read_text()
    # The fixture's single goal must reach the hover payload, and plotly.js
    # must be embedded (self-contained, works offline).
    assert "Lucien Laurent" in html
    assert "plotly" in html.lower()


def test_wc_goals_view_excludes_non_finals(wc_db):
    """A goal on the fixture's Friendly must never surface in wc_goals."""
    wc_db.execute(
        "INSERT INTO goals (match_date, home_team, away_team, team, scorer, "
        "minute, own_goal, penalty) VALUES "
        "('1930-07-13','Argentina','Chile','Argentina','Ghost',10,0,0)"
    )
    wc_db.commit()
    rows = art._fetch(wc_db)
    assert len(rows) == 1  # only the France-Mexico finals goal, no fan-out
    assert rows[0]["scorer"] == "Lucien Laurent"


def test_elo_river_is_written(tmp_path):
    conn = _schema_conn()
    conn.executemany(
        "INSERT INTO elo_history (match_date, home_team, away_team, home_score, "
        "away_score, home_elo_pre, away_elo_pre, home_elo_post, away_elo_post, "
        "exp_home, is_upset) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("1930-07-13", "France", "Mexico", 4, 1, 1500, 1450, 1520, 1430, 0.6, 0),
            ("1934-06-10", "France", "Italy", 1, 2, 1520, 1600, 1500, 1620, 0.4, 1),
        ],
    )
    conn.commit()
    out = art.build_elo_river(out_path=tmp_path / "rivers.png", conn=conn, top=2)
    assert out.exists() and out.stat().st_size > 0
    conn.close()


def test_constellation_is_written(tmp_path):
    conn = _schema_conn()
    conn.executemany(
        "INSERT INTO known_champions (year, champion) VALUES (?,?)",
        [(1930, "Uruguay"), (1958, "Brazil"), (1970, "Brazil")],
    )
    conn.commit()
    out = art.build_constellation(out_path=tmp_path / "constellation.png", conn=conn)
    assert out.exists() and out.stat().st_size > 0
    conn.close()


def test_constellation_requires_champions(tmp_path):
    conn = _schema_conn()
    with pytest.raises(ValueError):
        art.build_constellation(out_path=tmp_path / "x.png", conn=conn)
    conn.close()

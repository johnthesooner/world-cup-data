"""Tests for the world_cup_champions view.

Verifies both branches of the CASE that decides the champion: an outright
final, and a drawn final resolved via the penalty shootout.
"""

from __future__ import annotations

import pandas as pd


def test_outright_winner_and_shootout_resolution(champ_db):
    df = pd.read_sql_query(
        "SELECT year, champion FROM world_cup_champions ORDER BY year", champ_db
    )
    assert list(df["year"]) == [1930, 1934]
    # 1930: A 2-1 B -> outright winner.
    # 1934: C 1-1 D, shootout won by D -> resolved via the shootouts table.
    assert list(df["champion"]) == ["A", "D"]


def test_final_is_last_match_of_the_year(champ_db):
    # Insert an earlier same-year match; the view should still pick the later
    # one as the final, exercising the ROW_NUMBER ordering.
    champ_db.execute(
        "INSERT INTO matches (match_date, home_team, away_team, home_score, "
        "away_score, tournament, city, country, neutral) "
        "VALUES ('1930-07-01','A','B',0,5,'FIFA World Cup','x','y',1)"
    )
    champ_db.commit()
    champ = champ_db.execute(
        "SELECT champion FROM world_cup_champions WHERE year = 1930"
    ).fetchone()[0]
    assert champ == "A"  # still derives from the 1930-07-30 match, not 1930-07-01

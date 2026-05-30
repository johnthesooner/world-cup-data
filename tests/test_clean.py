"""Unit tests for the CSV cleaning step."""

from __future__ import annotations

import pandas as pd

from worldcup.build_db import _clean


def test_bool_flags_become_integers():
    df = pd.DataFrame(
        {
            "date": ["1930-07-13", "1930-07-14"],
            "home_team": ["France", "USA"],
            "away_team": ["Mexico", "Belgium"],
            "home_score": [4, 3],
            "away_score": [1, 0],
            "neutral": ["TRUE", "FALSE"],
        }
    )
    out = _clean(df)
    assert "match_date" in out.columns and "date" not in out.columns
    assert out["neutral"].tolist() == [1, 0]
    assert out["neutral"].dtype.kind in "iu"  # integer, not object/bool


def test_rows_without_scores_are_dropped_and_scores_are_int():
    df = pd.DataFrame(
        {
            "date": ["2026-06-01", "2026-06-02"],
            "home_team": ["A", "B"],
            "away_team": ["C", "D"],
            "home_score": [2.0, None],  # second row is an unplayed fixture
            "away_score": [1.0, 1.0],
        }
    )
    out = _clean(df)
    assert len(out) == 1
    assert out["home_score"].dtype.kind in "iu"
    assert out.iloc[0]["home_score"] == 2


def test_minute_is_nullable_integer():
    df = pd.DataFrame(
        {
            "date": ["1930-07-13", "1930-07-13"],
            "home_team": ["France", "France"],
            "away_team": ["Mexico", "Mexico"],
            "team": ["France", "Mexico"],
            "scorer": ["Laurent", "Unknown"],
            "minute": [19, None],
            "own_goal": ["FALSE", "FALSE"],
            "penalty": ["FALSE", "FALSE"],
        }
    )
    out = _clean(df)
    assert str(out["minute"].dtype) == "Int64"
    assert out["minute"].isna().sum() == 1

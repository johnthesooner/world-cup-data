"""Tests for the data-quality validation step."""

from __future__ import annotations

import pytest

from worldcup.validate import DataValidationError, validate


def test_valid_dataset_passes(wc_db):
    # Three World Cup matches; the Friendly is excluded by the view.
    assert validate(wc_db, min_matches=2) == 3


def test_too_few_matches_raises(wc_db):
    with pytest.raises(DataValidationError, match="truncated"):
        validate(wc_db, min_matches=100)


def test_duplicate_match_key_raises(wc_db):
    # A second France-Mexico on the same date breaks the join-key uniqueness
    # that the goals/shootouts joins rely on.
    wc_db.execute(
        "INSERT INTO matches (match_date, home_team, away_team, home_score, "
        "away_score, tournament, city, country, neutral) "
        "VALUES ('1930-07-13','France','Mexico',0,0,'FIFA World Cup','x','y',1)"
    )
    wc_db.commit()
    with pytest.raises(DataValidationError, match="duplicate match keys"):
        validate(wc_db, min_matches=2)


def test_missing_linked_goals_raises(wc_db):
    wc_db.execute("DELETE FROM goals")
    wc_db.commit()
    with pytest.raises(DataValidationError, match="no goals rows"):
        validate(wc_db, min_matches=2)


def test_team_without_confederation_mapping_raises(wc_db):
    # Adding a finals team without a dim_team row must trip the coverage check.
    wc_db.execute(
        "INSERT INTO matches (match_date, home_team, away_team, home_score, "
        "away_score, tournament, city, country, neutral) "
        "VALUES ('1934-05-27','Atlantis','Mu',1,0,'FIFA World Cup','x','y',1)"
    )
    wc_db.commit()
    with pytest.raises(DataValidationError, match="missing a dim_team"):
        validate(wc_db, min_matches=2)

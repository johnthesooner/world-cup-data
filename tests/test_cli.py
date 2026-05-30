"""Tests for the parameterized team query.

`team_queries` is the pure data layer behind `worldcup team`; testing it here
avoids subprocess plumbing and proves that user values flow through as bound
SQL parameters rather than string-formatted into the query.
"""

from __future__ import annotations

from worldcup.cli import team_queries


def test_team_record_matches_fixture(wc_db):
    out = team_queries(wc_db, "Brazil")
    # In the fixture Brazil appears once (lost 1-2 to Yugoslavia).
    rec = out["record"].iloc[0]
    assert rec["played"] == 1 and rec["losses"] == 1
    assert rec["goals_for"] == 1 and rec["goals_against"] == 2


def test_since_filter_excludes_earlier_matches(wc_db):
    # All fixture WC matches are 1930; --since 2000 should return nothing.
    rec = team_queries(wc_db, "Brazil", since=2000)["record"].iloc[0]
    assert rec["played"] == 0


def test_team_name_is_bound_not_formatted(wc_db):
    # A SQL fragment as the team name would inject if not parameterized; here
    # it just returns zero rows because no team is literally called that.
    rec = team_queries(wc_db, "Brazil' OR '1'='1")["record"].iloc[0]
    assert rec["played"] == 0

"""Tests for the queries.sql parser and chart-spec parser."""

from __future__ import annotations

import re

from worldcup import config
from worldcup.analyze import _parse_chart_spec, parse_queries


def test_parses_every_named_block_and_skips_preamble():
    blocks = parse_queries(config.QUERIES_PATH.read_text())
    # The file currently defines 13 analyses (11 original + 2 ELO queries).
    assert len(blocks) == 13
    for b in blocks:
        assert b["title"]  # non-empty title
        # A statement appears at some line start (blocks may open with comments).
        assert re.search(r"(?im)^\s*(select|with)\b", b["sql"])
        assert "-- name:" not in b["sql"]  # title line not leaked into SQL


def test_chart_directives_are_parsed_correctly():
    blocks = parse_queries(config.QUERIES_PATH.read_text())
    charted = [b for b in blocks if b["chart"]]
    # 6 charted queries: 1 line (goals by year) + 5 bars (scorers, titles,
    # titles-by-confederation, goal-timing, peak ELO).
    kinds = sorted(b["chart"]["kind"] for b in charted)
    assert kinds == ["bar", "bar", "bar", "bar", "bar", "line"]
    by_year = next(b for b in blocks if b["title"].startswith("Tournaments"))
    assert by_year["chart"] == {
        "kind": "line",
        "x": "year",
        "y": "goals_per_match",
        "title": "Goals per match, World Cup finals",
    }


def test_parse_chart_spec_handles_titles_with_commas():
    spec = _parse_chart_spec(" line | x=year | y=gpm | title=Goals per match, finals ")
    assert spec == {
        "kind": "line",
        "x": "year",
        "y": "gpm",
        "title": "Goals per match, finals",
    }

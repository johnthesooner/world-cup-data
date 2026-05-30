"""Consistency tests for the curated reference data."""

from __future__ import annotations

from worldcup import reference


def test_every_confederation_value_is_known():
    assert set(reference.CONFEDERATION.values()) <= set(reference.CONFEDERATIONS)


def test_every_known_champion_is_a_mapped_team():
    # If a champion lacks a confederation, the "titles by confederation" query
    # would silently drop that title.
    missing = sorted(set(reference.KNOWN_CHAMPIONS.values()) - reference.CONFEDERATION.keys())
    assert missing == [], f"champions without a confederation: {missing}"


def test_known_champions_span_every_tournament_year():
    years = sorted(reference.KNOWN_CHAMPIONS)
    # 1930-2022, excluding 1942 and 1946 (no tournament during WWII).
    expected = [y for y in range(1930, 2023, 4) if y not in (1942, 1946)]
    assert years == expected

"""Curated reference data that the source dataset does not provide.

The match CSVs carry no confederation labels and never tag which match was the
final, so two things are supplied here and loaded into dimension tables at build
time (see build_db): the confederation of every team that has reached a World
Cup finals, and the canonical list of champions for cross-checking the
heuristic the database derives (see the world_cup_champions view in schema.sql).
"""

from __future__ import annotations

# Confederation membership uses each nation's CURRENT confederation. A few have
# switched over the decades -- Australia (OFC -> AFC, 2006) and Israel
# (AFC -> UEFA, 1994) are the notable cases here -- so a confederation total is
# "by today's map", not "at the time the matches were played".
CONFEDERATION: dict[str, str] = {
    # CONMEBOL (South America)
    "Argentina": "CONMEBOL", "Bolivia": "CONMEBOL", "Brazil": "CONMEBOL",
    "Chile": "CONMEBOL", "Colombia": "CONMEBOL", "Ecuador": "CONMEBOL",
    "Paraguay": "CONMEBOL", "Peru": "CONMEBOL", "Uruguay": "CONMEBOL",
    # UEFA (Europe)
    "Austria": "UEFA", "Belgium": "UEFA", "Bosnia and Herzegovina": "UEFA",
    "Bulgaria": "UEFA", "Croatia": "UEFA", "Czech Republic": "UEFA",
    "Czechoslovakia": "UEFA", "Denmark": "UEFA", "England": "UEFA",
    "France": "UEFA", "German DR": "UEFA", "Germany": "UEFA", "Greece": "UEFA",
    "Hungary": "UEFA", "Iceland": "UEFA", "Israel": "UEFA", "Italy": "UEFA",
    "Netherlands": "UEFA", "Northern Ireland": "UEFA", "Norway": "UEFA",
    "Poland": "UEFA", "Portugal": "UEFA", "Republic of Ireland": "UEFA",
    "Romania": "UEFA", "Russia": "UEFA", "Scotland": "UEFA", "Serbia": "UEFA",
    "Slovakia": "UEFA", "Slovenia": "UEFA", "Spain": "UEFA", "Sweden": "UEFA",
    "Switzerland": "UEFA", "Turkey": "UEFA", "Ukraine": "UEFA", "Wales": "UEFA",
    "Yugoslavia": "UEFA",
    # CONCACAF (North/Central America & Caribbean)
    "Canada": "CONCACAF", "Costa Rica": "CONCACAF", "Cuba": "CONCACAF",
    "El Salvador": "CONCACAF", "Haiti": "CONCACAF", "Honduras": "CONCACAF",
    "Jamaica": "CONCACAF", "Mexico": "CONCACAF", "Panama": "CONCACAF",
    "Trinidad and Tobago": "CONCACAF", "United States": "CONCACAF",
    # CAF (Africa)
    "Algeria": "CAF", "Angola": "CAF", "Cameroon": "CAF", "DR Congo": "CAF",
    "Egypt": "CAF", "Ghana": "CAF", "Ivory Coast": "CAF", "Morocco": "CAF",
    "Nigeria": "CAF", "Senegal": "CAF", "South Africa": "CAF", "Togo": "CAF",
    "Tunisia": "CAF",
    # AFC (Asia)
    "Australia": "AFC", "China PR": "AFC", "Indonesia": "AFC", "Iran": "AFC",
    "Iraq": "AFC", "Japan": "AFC", "Kuwait": "AFC", "North Korea": "AFC",
    "Qatar": "AFC", "Saudi Arabia": "AFC", "South Korea": "AFC",
    "United Arab Emirates": "AFC",
    # OFC (Oceania)
    "New Zealand": "OFC",
}

CONFEDERATIONS = ("CONMEBOL", "UEFA", "CONCACAF", "CAF", "AFC", "OFC")

# Canonical World Cup champions, used only to cross-check the database's derived
# champions. Pre-1990 West Germany titles (1954, 1974, 1990) appear under
# "Germany" to match the dataset's naming convention.
KNOWN_CHAMPIONS: dict[int, str] = {
    1930: "Uruguay", 1934: "Italy", 1938: "Italy", 1950: "Uruguay",
    1954: "Germany", 1958: "Brazil", 1962: "Brazil", 1966: "England",
    1970: "Brazil", 1974: "Germany", 1978: "Argentina", 1982: "Italy",
    1986: "Argentina", 1990: "Germany", 1994: "Brazil", 1998: "France",
    2002: "Brazil", 2006: "Italy", 2010: "Spain", 2014: "Germany",
    2018: "France", 2022: "Argentina",
}

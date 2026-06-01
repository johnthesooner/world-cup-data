"""Build the SQLite database from the cached CSVs.

Applies sql/schema.sql, then cleans and loads each CSV into its table. Cleaning
is light: rename the CSV's `date` column to `match_date`, coerce the TRUE/FALSE
text flags to 0/1 integers, and make the goal `minute` a nullable integer.
The freshly loaded database is validated before the function returns.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import pandas as pd

from . import config, reference
from .fetch_data import fetch
from .models import compute_elo_ratings
from .validate import validate

log = logging.getLogger(__name__)

BOOL_COLS = {"neutral", "own_goal", "penalty"}

# Re-exported for callers/tests that imported these from build_db historically.
DB_PATH = config.DB_PATH


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={"date": "match_date"})
    for col in df.columns.intersection(BOOL_COLS):
        # CSV stores these as the strings "TRUE"/"FALSE".
        df[col] = (df[col].astype(str).str.upper() == "TRUE").astype(int)
    if {"home_score", "away_score"}.issubset(df.columns):
        # A handful of fixtures are listed without a result (unplayed or
        # unrecorded); drop them so the score columns stay non-null integers.
        before = len(df)
        df = df.dropna(subset=["home_score", "away_score"]).copy()
        if (dropped := before - len(df)):
            log.info("  clean   dropped %d row(s) with no score", dropped)
        df["home_score"] = df["home_score"].astype(int)
        df["away_score"] = df["away_score"].astype(int)
    if "minute" in df.columns:
        df["minute"] = pd.to_numeric(df["minute"], errors="coerce").astype("Int64")
    return df


def build() -> Path:
    results, goalscorers, shootouts = fetch()

    tables = {
        "matches": _clean(pd.read_csv(results)),
        "goals": _clean(pd.read_csv(goalscorers)),
        "shootouts": _clean(pd.read_csv(shootouts)),
    }

    with sqlite3.connect(config.DB_PATH) as conn:
        conn.executescript(config.SCHEMA_PATH.read_text())
        for name, df in tables.items():
            df.to_sql(name, conn, if_exists="append", index=False)
            log.info("  loaded  %6s rows -> %s", f"{len(df):,}", name)

        _load_reference(conn)
        wc = validate(conn)

        # ELO ratings over all matches; write WC rows to elo_history
        elo_df = compute_elo_ratings(conn)
        elo_df.to_sql("elo_history", conn, if_exists="append", index=False)
        log.info("  loaded  %6s rows -> elo_history", f"{len(elo_df):,}")

        log.info(
            "\nDatabase ready: %s  (%s World Cup finals matches)",
            config.DB_PATH,
            f"{wc:,}",
        )
    return config.DB_PATH


def ensure_db() -> Path:
    """Build the database if it does not exist yet; return its path."""
    if not config.DB_PATH.exists():
        log.info("No database found — building it first.\n")
        build()
    return config.DB_PATH


def _load_reference(conn: sqlite3.Connection) -> None:
    """Populate the curated dimension tables from worldcup.reference."""
    conn.executemany(
        "INSERT INTO dim_team (team, confederation) VALUES (?, ?)",
        reference.CONFEDERATION.items(),
    )
    conn.executemany(
        "INSERT INTO known_champions (year, champion) VALUES (?, ?)",
        reference.KNOWN_CHAMPIONS.items(),
    )
    log.info(
        "  loaded  %6s rows -> dim_team, %s rows -> known_champions",
        f"{len(reference.CONFEDERATION):,}",
        f"{len(reference.KNOWN_CHAMPIONS):,}",
    )


if __name__ == "__main__":
    config.setup_logging()
    build()

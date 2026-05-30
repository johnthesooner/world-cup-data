"""Post-load data-quality checks the analysis depends on.

Run automatically at the end of a build, or standalone against an existing
database:

    python -m worldcup.validate     # opens worldcup.db read-only and checks it

Checks raise DataValidationError (never bare assert, which `python -O` would
strip) so a poisoned download or schema drift fails loudly here instead of
surfacing as silently wrong numbers downstream.
"""

from __future__ import annotations

import logging
import sqlite3

from . import config

log = logging.getLogger(__name__)


class DataValidationError(RuntimeError):
    """Raised when the loaded database violates an expected invariant."""


def _scalar(conn: sqlite3.Connection, sql: str) -> int:
    return conn.execute(sql).fetchone()[0]


def validate(conn: sqlite3.Connection, min_matches: int = config.MIN_WC_MATCHES) -> int:
    """Assert invariants the analysis relies on; return the WC match count.

    Raises DataValidationError on the first violated invariant.
    """
    wc = _scalar(conn, "SELECT COUNT(*) FROM world_cup_matches")
    if wc < min_matches:
        raise DataValidationError(
            f"only {wc} World Cup matches (< {min_matches}); dataset looks truncated"
        )

    nulls = _scalar(
        conn,
        "SELECT COUNT(*) FROM matches WHERE home_score IS NULL OR away_score IS NULL",
    )
    if nulls:
        raise DataValidationError(f"{nulls} matches have null scores")

    # The goals/shootouts joins assume (date, home, away) is unique per WC match.
    dup_keys = _scalar(
        conn,
        "SELECT COUNT(*) FROM (SELECT 1 FROM world_cup_matches "
        "GROUP BY match_date, home_team, away_team HAVING COUNT(*) > 1)",
    )
    if dup_keys:
        raise DataValidationError(
            f"{dup_keys} duplicate match keys would inflate goal/shootout joins"
        )

    # Every finals team must have a confederation, or by-confederation rollups
    # silently drop teams.
    unmapped = _scalar(
        conn,
        "SELECT COUNT(*) FROM ("
        "  SELECT home_team AS team FROM world_cup_matches "
        "  UNION SELECT away_team FROM world_cup_matches"
        ") t LEFT JOIN dim_team d ON d.team = t.team WHERE d.team IS NULL",
    )
    if unmapped:
        raise DataValidationError(
            f"{unmapped} finals team(s) missing a dim_team confederation mapping"
        )

    # Every linked table should resolve to at least some WC matches.
    for tbl in ("goals", "shootouts"):
        joined = _scalar(
            conn,
            f"SELECT COUNT(*) FROM {tbl} t JOIN world_cup_matches m "
            "ON m.match_date = t.match_date AND m.home_team = t.home_team "
            "AND m.away_team = t.away_team",
        )
        if joined == 0:
            raise DataValidationError(f"no {tbl} rows joined to World Cup matches")
        log.info("  check   %s -> %s rows linked to WC matches", tbl, f"{joined:,}")

    log.info("  check   invariants OK")
    return wc


def main() -> None:
    config.setup_logging()
    if not config.DB_PATH.exists():
        raise SystemExit(f"no database at {config.DB_PATH} — run the pipeline first")
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        wc = validate(conn)
    log.info("OK: %s World Cup finals matches", f"{wc:,}")


if __name__ == "__main__":
    main()

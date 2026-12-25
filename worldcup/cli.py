"""Command-line interface.

    worldcup                      # default: build if needed, then full report
    worldcup --rebuild            # re-download the dataset, rebuild, report
    worldcup build [--rebuild]    # build/validate the database only
    worldcup report               # write reports/report.md + charts, print tables
    worldcup report --pdf         # also produce reports/WorldCup_Analytics.pdf
    worldcup report --html        # also produce reports/report.html (Plotly)
    worldcup validate             # data-quality checks (read-only)
    worldcup team NAME [--since YEAR] [--include-qualifiers]
    worldcup predict HOME AWAY [--neutral]
    worldcup simulate [--n 10000] [--top N]
    worldcup score                # score the published 2026 forecast
    worldcup art [--no-html] [--no-png]   # generative "Heartbeat" data-art

The `team` and `predict` commands demonstrate parameterized queries / model use:
user-supplied values are never string-formatted into SQL.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3

import pandas as pd

from . import config
from .analyze import run
from .art import build_all as build_art
from .build_db import build, ensure_db
from .fetch_data import fetch
from .forecast import generate_forecast
from .models import fit_poisson_dc, predict_match, simulate_2026
from .report import generate_report
from .scorecard import generate_scorecard
from .validate import main as validate_main

log = logging.getLogger(__name__)

FINALS_ONLY = ("FIFA World Cup",)
WITH_QUALIFIERS = ("FIFA World Cup", "FIFA World Cup qualification")


def team_queries(
    conn: sqlite3.Connection,
    name: str,
    since: int = 0,
    include_qualifiers: bool = False,
) -> dict[str, pd.DataFrame]:
    """Return the three DataFrames a team report is built from.

    Pure data function: takes a connection (testable against any fixture) and
    binds every user value as a SQL parameter. The IN-clause placeholders are
    the only thing string-formatted into the SQL, and only ever as '?' marks.
    """
    tournaments = WITH_QUALIFIERS if include_qualifiers else FINALS_ONLY
    placeholders = ",".join("?" for _ in tournaments)
    since_date = f"{since:04d}-01-01"

    appearances = f"""
        WITH appearances AS (
            SELECT match_date, home_team AS team, home_score AS gf, away_score AS ga
            FROM matches WHERE tournament IN ({placeholders}) AND match_date >= ?
            UNION ALL
            SELECT match_date, away_team AS team, away_score AS gf, home_score AS ga
            FROM matches WHERE tournament IN ({placeholders}) AND match_date >= ?
        )
    """
    base_params = [*tournaments, since_date, *tournaments, since_date]

    record_sql = appearances + """
        SELECT COUNT(*) AS played,
               SUM(gf > ga) AS wins,
               SUM(gf = ga) AS draws,
               SUM(gf < ga) AS losses,
               SUM(gf) AS goals_for,
               SUM(ga) AS goals_against
        FROM appearances WHERE team = ?
    """
    by_year_sql = appearances + """
        SELECT CAST(strftime('%Y', match_date) AS INTEGER) AS year,
               COUNT(*) AS matches,
               SUM(gf > ga) AS wins,
               SUM(gf = ga) AS draws,
               SUM(gf < ga) AS losses
        FROM appearances WHERE team = ? GROUP BY year ORDER BY year
    """
    scorers_sql = f"""
        SELECT g.scorer, COUNT(*) AS goals
        FROM goals g
        JOIN matches m ON m.match_date = g.match_date
                      AND m.home_team = g.home_team
                      AND m.away_team = g.away_team
        WHERE m.tournament IN ({placeholders}) AND m.match_date >= ?
              AND g.own_goal = 0 AND g.team = ? AND g.scorer IS NOT NULL
        GROUP BY g.scorer ORDER BY goals DESC LIMIT 10
    """
    return {
        "record": pd.read_sql_query(record_sql, conn, params=[*base_params, name]),
        "by_year": pd.read_sql_query(by_year_sql, conn, params=[*base_params, name]),
        "scorers": pd.read_sql_query(
            scorers_sql, conn, params=[*tournaments, since_date, name]
        ),
    }


def _team_report(name: str, since: int = 0, include_qualifiers: bool = False) -> None:
    ensure_db()
    pd.set_option("display.max_rows", None)
    pd.set_option("display.width", None)

    scope = "World Cup + qualifiers" if include_qualifiers else "World Cup finals"
    since_note = f", since {since}" if since else ""
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        out = team_queries(conn, name, since, include_qualifiers)

    if not out["record"]["played"].iloc[0]:
        print(f"\nNo {scope} matches found for {name!r}{since_note}.\n")
        return

    print(f"\n{name} — {scope}{since_note}")
    print("=" * 72)
    print("Overall record:")
    print(out["record"].to_string(index=False))
    print("\nBy year:")
    print(out["by_year"].to_string(index=False))
    print("\nTop scorers:")
    print(
        out["scorers"].to_string(index=False)
        if not out["scorers"].empty
        else "  (no goal data)"
    )
    print()


def _predict_cmd(home: str, away: str, neutral: bool) -> None:
    """Print a formatted match prediction using the Poisson-DC model."""
    ensure_db()
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        try:
            params = fit_poisson_dc(conn)
            result = predict_match(params, home, away, neutral=neutral)
        except ValueError as exc:
            print(f"\nError: {exc}\n")
            return

    venue = "neutral ground" if neutral else "home soil"
    print(f"\n{home} vs {away}  [{venue}]")
    print("=" * 50)
    print(f"  Home win : {result['home_win'] * 100:5.1f}%")
    print(f"  Draw     : {result['draw'] * 100:5.1f}%")
    print(f"  Away win : {result['away_win'] * 100:5.1f}%")
    print(f"  Expected : {result['exp_home']:.2f} – {result['exp_away']:.2f}")
    print()


def _simulate_cmd(n_sims: int, top: int) -> None:
    """Run Monte Carlo tournament simulation and print the top results."""
    ensure_db()
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        params = fit_poisson_dc(conn)

    print(f"\nMonte Carlo 2026 simulation  (n={n_sims:,})")
    print("=" * 50)
    df = simulate_2026(params, n_sims=n_sims)
    pd.set_option("display.max_rows", None)
    pd.set_option("display.width", None)
    print(df.head(top).to_string(index=False))
    print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="worldcup", description="World Cup analytics")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="re-download the dataset and rebuild the database",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("build", help="build/validate the database only")

    report_p = sub.add_parser("report", help="write reports/report.md and print tables")
    report_p.add_argument(
        "--pdf", action="store_true", help="also write reports/WorldCup_Analytics.pdf"
    )
    report_p.add_argument(
        "--html", action="store_true", help="also write reports/report.html (Plotly)"
    )

    sub.add_parser("validate", help="run data-quality checks (read-only)")

    team = sub.add_parser("team", help="per-team report")
    team.add_argument("name", help="team name, e.g. Brazil")
    team.add_argument("--since", type=int, default=0, help="only matches from this year on")
    team.add_argument(
        "--include-qualifiers",
        action="store_true",
        help="include World Cup qualification matches, not just the finals",
    )

    forecast_p = sub.add_parser(
        "forecast", help="re-run the 2026 simulation and write reports/wc2026_forecast_rerun.md"
    )
    forecast_p.add_argument(
        "--n", type=int, default=10_000, help="number of simulations (default 10000)"
    )

    sub.add_parser("score", help="score the published 2026 forecast and write reports/wc2026_scorecard.md")

    predict_p = sub.add_parser("predict", help="predict a match outcome (Poisson-DC model)")
    predict_p.add_argument("home", help="home team name")
    predict_p.add_argument("away", help="away team name")
    predict_p.add_argument("--neutral", action="store_true", help="treat as a neutral-venue match")

    sim_p = sub.add_parser("simulate", help="Monte Carlo 2026 World Cup simulation")
    sim_p.add_argument(
        "--n", type=int, default=10_000, help="number of simulations (default 10000)"
    )
    sim_p.add_argument("--top", type=int, default=16, help="show top N teams (default 16)")

    art_p = sub.add_parser(
        "art", help="render the 'Heartbeat of the World Cup' generative data-art"
    )
    art_p.add_argument("--no-png", action="store_true", help="skip the static PNG poster")
    art_p.add_argument("--no-html", action="store_true", help="skip the interactive HTML")

    return parser


def main(argv: list[str] | None = None) -> None:
    config.setup_logging()
    args = build_parser().parse_args(argv)
    command = args.command or "report"

    if args.rebuild:
        fetch(force=True)
        build()

    if command == "build":
        if not args.rebuild:
            build()
    elif command == "report":
        pdf = getattr(args, "pdf", False)
        html = getattr(args, "html", False)
        generate_report(pdf=pdf, html=html)
        run()
    elif command == "validate":
        validate_main()
    elif command == "team":
        _team_report(args.name, since=args.since, include_qualifiers=args.include_qualifiers)
    elif command == "forecast":
        ensure_db()
        with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
            path = generate_forecast(conn, n_sims=args.n)
        print(f"\nForecast written -> {path}\n")
    elif command == "score":
        ensure_db()
        with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
            print(f"\nScorecard written -> {generate_scorecard(conn)}\n")
    elif command == "predict":
        _predict_cmd(args.home, args.away, neutral=args.neutral)
    elif command == "simulate":
        _simulate_cmd(args.n, args.top)
    elif command == "art":
        for path in build_art(no_png=args.no_png, no_html=args.no_html):
            print(f"Wrote {path}")


if __name__ == "__main__":
    main()

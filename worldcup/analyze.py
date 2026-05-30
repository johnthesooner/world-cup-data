"""Run the analysis queries and print (and optionally chart) the results.

Parses sql/queries.sql into named blocks. Each block starts with a
"-- name: <title>" header and may carry a "-- chart:" directive of the form:

    -- chart: <line|bar> | x=<col> | y=<col> | title=<text>

Blocks with a chart directive are also rendered to a PNG under charts/.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: write files, never open a window
import matplotlib.pyplot as plt
import pandas as pd

from . import config
from .build_db import ensure_db

log = logging.getLogger(__name__)


def parse_queries(text: str) -> list[dict]:
    """Split queries.sql into [{title, chart, sql}] blocks."""
    blocks = []
    # re.split keeps the file preamble as the first element; a real block always
    # contains a SQL statement, so skip any chunk that has none.
    for chunk in re.split(r"(?m)^-- name:", text):
        chunk = chunk.strip()
        if not chunk or not re.search(r"(?im)^\s*(select|with)\b", chunk):
            continue
        lines = chunk.splitlines()
        title = lines[0].strip()
        chart = None
        for line in lines[1:]:
            if line.strip().startswith("-- chart:"):
                chart = _parse_chart_spec(line.split("-- chart:", 1)[1])
        sql = "\n".join(lines[1:]).strip()
        blocks.append({"title": title, "chart": chart, "sql": sql})
    return blocks


def _parse_chart_spec(spec: str) -> dict:
    parts = [p.strip() for p in spec.split("|")]
    out = {"kind": parts[0]}
    for part in parts[1:]:
        key, _, val = part.partition("=")
        out[key.strip()] = val.strip()
    return out


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")


def _render_chart(df: pd.DataFrame, chart: dict, title: str) -> Path:
    config.CHART_DIR.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 5))
    x, y = chart["x"], chart["y"]
    if chart["kind"] == "bar":
        ax.bar(df[x].astype(str), df[y])
        ax.tick_params(axis="x", rotation=45)
    else:
        ax.plot(df[x], df[y], marker="o")
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.set_title(chart.get("title", title))
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    path = config.CHART_DIR / f"{_slug(title)}.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def run_analyses(conn: sqlite3.Connection) -> list[dict]:
    """Execute every query block against conn, rendering any declared charts.

    Returns [{title, df, chart_path}] so callers (stdout printer, report writer)
    share one execution path.
    """
    results = []
    for block in parse_queries(config.QUERIES_PATH.read_text()):
        df = pd.read_sql_query(block["sql"], conn)
        chart_path = None
        if block["chart"]:
            chart_path = _render_chart(df, block["chart"], block["title"])
        results.append({"title": block["title"], "df": df, "chart_path": chart_path})
    return results


def run() -> None:
    ensure_db()

    # Print every row a query returns; row limits belong in the SQL (LIMIT), not
    # here, so an unbounded result like "by year" is never silently truncated.
    pd.set_option("display.max_rows", None)
    pd.set_option("display.width", None)

    # Read-only: the analysis step must never be able to mutate the database.
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        for r in run_analyses(conn):
            print("\n" + "=" * 72)
            print(r["title"])
            print("=" * 72)
            print(r["df"].to_string(index=False))
            if r["chart_path"]:
                print(f"\n  chart saved -> {r['chart_path'].relative_to(config.ROOT)}")
    print()


if __name__ == "__main__":
    config.setup_logging()
    run()

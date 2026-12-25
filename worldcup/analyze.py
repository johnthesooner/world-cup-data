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
import numpy as np
import pandas as pd
from scipy import stats

from . import config
from .build_db import ensure_db
from .utils import slug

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
    path = config.CHART_DIR / f"{slug(title)}.png"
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

        print("\n" + "=" * 72)
        print("M3 analytical charts")
        print("=" * 72)
        for r in run_m3_charts(conn):
            print(f"  {r['title']}")
            print(f"    chart saved -> {r['chart_path'].relative_to(config.ROOT)}")
    print()


# ─────────────────────────────────────────────────────────────────────────
# M3 analytical charts (not SQL-driven; computed in Python)
# ─────────────────────────────────────────────────────────────────────────

# Era definitions for small-multiples panel chart
_ERAS = [
    (1930, 1938, "Pioneer Era"),
    (1950, 1966, "Post-War Era"),
    (1970, 1982, "Total Football"),
    (1986, 1998, "Tactical Era"),
    (2002, 2014, "Modern Era"),
    (2018, 2022, "Ultra-Modern"),
]


def host_advantage_vs_elo(conn: sqlite3.Connection, n_boot: int = 10_000) -> pd.DataFrame:
    """Points share above what ELO expects, for hosts and for neutral-ground teams.

    A win counts 1 and a draw 0.5. The expectation uses only the two teams' ratings
    before the match, with no home bonus, so whatever hosts win beyond it can't be
    explained by the host being the stronger team. Intervals are 95% bootstraps.
    """
    df = pd.read_sql_query(
        """
        SELECT m.neutral, m.home_score, m.away_score, e.home_elo_pre, e.away_elo_pre
        FROM world_cup_matches m
        JOIN elo_history e ON e.match_date = m.match_date
                          AND e.home_team = m.home_team AND e.away_team = m.away_team
        """,
        conn,
    )
    actual = (np.sign(df["home_score"] - df["away_score"]) + 1) / 2
    expected = 1 / (1 + 10 ** ((df["away_elo_pre"] - df["home_elo_pre"]) / 400))
    df["extra"] = (actual - expected) * 100

    rng = np.random.default_rng(42)
    rows = []
    for neutral, label in [(0, "Host nation"), (1, "First-listed team,\nneutral ground")]:
        extra = df.loc[df["neutral"] == neutral, "extra"].to_numpy()
        means = extra[rng.integers(0, len(extra), (n_boot, len(extra)))].mean(axis=1)
        lo, hi = np.percentile(means, [2.5, 97.5])
        rows.append({"group": label, "matches": len(extra), "extra_points_pct": extra.mean(),
                     "low": lo, "high": hi})
    return pd.DataFrame(rows)


def _m3_bootstrap_host_advantage(conn: sqlite3.Connection) -> Path:
    """Chart of :func:`host_advantage_vs_elo`. Returns the chart path."""
    res = host_advantage_vs_elo(conn).iloc[::-1]
    config.CHART_DIR.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 3.4))
    ax.axvline(0, color="#888", linewidth=1)
    ax.hlines(res["group"], res["low"], res["high"], color=["#9aa3af", "#1565C0"], linewidth=4)
    ax.scatter(res["extra_points_pct"], res["group"], color=["#9aa3af", "#1565C0"], s=90, zorder=3)
    for row in res.itertuples():
        ax.annotate(f"{row.extra_points_pct:+.1f} ({row.low:+.1f} to {row.high:+.1f}), {row.matches} matches",
                    (row.extra_points_pct, row.group), xytext=(0, 12),
                    textcoords="offset points", ha="center", fontsize=9)
    ax.set_xlim(-10, 32)
    ax.margins(y=0.45)
    ax.set_xlabel("Share of points won above what team strength (ELO) predicts, percentage points")
    ax.set_title("World Cup hosts do better than their strength predicts", loc="left", fontsize=13)
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.tight_layout()
    path = config.CHART_DIR / "host_advantage_bootstrap.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    log.info("  M3      bootstrap CI chart -> %s", path.name)
    return path


def _m3_goals_trend_ols(conn: sqlite3.Connection) -> Path:
    """OLS regression on goals-per-match over time with prediction interval band."""
    df = pd.read_sql_query(
        """
        SELECT CAST(strftime('%Y', match_date) AS INTEGER) AS year,
               ROUND(AVG(home_score + away_score), 4) AS gpm
        FROM world_cup_matches
        GROUP BY year ORDER BY year
        """,
        conn,
    )
    x = df["year"].to_numpy(dtype=float)
    y = df["gpm"].to_numpy(dtype=float)
    n = len(x)

    slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
    x_bar = x.mean()
    y_hat = intercept + slope * x
    residuals = y - y_hat
    mse = (residuals ** 2).sum() / (n - 2)
    s_xx = ((x - x_bar) ** 2).sum()

    # Prediction interval (not confidence interval) for each observed x
    t_crit = stats.t.ppf(0.975, df=n - 2)
    pi_half = t_crit * np.sqrt(mse * (1 + 1 / n + (x - x_bar) ** 2 / s_xx))

    # The all-years line is steep because of the high-scoring 1930s to 1950s, so
    # fit 1962 onward as well before calling this a continuing trend.
    recent = x >= 1962
    late = stats.linregress(x[recent], y[recent])

    config.CHART_DIR.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.scatter(x, y, color="#1565C0", zorder=5, label="Observed")
    ax.plot(x, y_hat, color="#E53935", linewidth=2,
            label=f"All years  (slope={slope:.4f}, R²={r_value**2:.3f}, p={p_value:.5f})")
    ax.fill_between(x, y_hat - pi_half, y_hat + pi_half,
                    alpha=0.18, color="#E53935", label="95 % prediction interval")
    ax.set_xlabel("Year")
    ax.plot(x[recent], late.intercept + late.slope * x[recent], color="#1565C0", linewidth=2,
            linestyle="--", label=f"1962 onward  (slope={late.slope:.4f}, p={late.pvalue:.2f})")
    ax.set_ylabel("Goals per match")
    ax.set_title("Goals per match fell before 1962 and have been roughly level since")
    ax.legend(fontsize=9)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    path = config.CHART_DIR / "goals_trend_ols.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    log.info("  M3      OLS trend chart -> %s", path.name)
    return path


def _m3_era_small_multiples(conn: sqlite3.Connection) -> Path:
    """6-panel small-multiples of goals per match by era (Tufte-style)."""
    df = pd.read_sql_query(
        """
        SELECT CAST(strftime('%Y', match_date) AS INTEGER) AS year,
               ROUND(AVG(home_score + away_score), 2) AS gpm
        FROM world_cup_matches
        GROUP BY year ORDER BY year
        """,
        conn,
    )
    # Global y-limits for identical axes
    y_min = max(0.0, df["gpm"].min() - 0.3)
    y_max = df["gpm"].max() + 0.3

    fig, axes = plt.subplots(2, 3, figsize=(13, 7), sharey=True)
    fig.suptitle("Goals per match by era (small multiples)", fontsize=14)

    for ax, (y_lo, y_hi, label) in zip(axes.flat, _ERAS, strict=False):
        era_df = df[(df["year"] >= y_lo) & (df["year"] <= y_hi)]
        ax.plot(era_df["year"], era_df["gpm"], "o-", color="#1565C0", linewidth=1.8, markersize=5)
        ax.set_title(f"{label}\n{y_lo}–{y_hi}", fontsize=10)
        ax.set_ylim(y_min, y_max)
        ax.set_xticks(era_df["year"].tolist())
        ax.tick_params(axis="x", labelsize=7, rotation=45)
        ax.tick_params(axis="y", labelsize=8)
        ax.grid(True, alpha=0.25)
        # Minimal spine (Tufte)
        for spine in ["top", "right"]:
            ax.spines[spine].set_visible(False)

    # Label shared axes
    for ax in axes[:, 0]:
        ax.set_ylabel("Goals / match", fontsize=9)
    for ax in axes[1, :]:
        ax.set_xlabel("Year", fontsize=9)

    fig.tight_layout()
    path = config.CHART_DIR / "era_small_multiples.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    log.info("  M3      era small-multiples -> %s", path.name)
    return path


def _m3_treemap_appearances(conn: sqlite3.Connection) -> Path:
    """Treemap of World Cup finals appearances by nation (row-based squarify, no deps)."""
    df = pd.read_sql_query(
        """
        SELECT team, COUNT(*) AS n
        FROM (
            SELECT home_team AS team FROM world_cup_matches
            UNION ALL
            SELECT away_team FROM world_cup_matches
        )
        GROUP BY team ORDER BY n DESC LIMIT 30
        """,
        conn,
    )
    labels = df["team"].tolist()
    values = df["n"].tolist()
    total = sum(values)

    # Row-based squarify: pack tiles into rows to minimise worst aspect ratio
    def _squarify(vals: list[float], x: float, y: float, w: float, h: float) -> list[tuple]:
        """Return list of (x, y, w, h) rects for each value."""
        if not vals:
            return []
        if len(vals) == 1:
            return [(x, y, w, h)]
        rects = []
        row: list[float] = []
        row_sum = 0.0
        remaining = list(vals)

        while remaining:
            v = remaining[0]
            trial = row + [v]
            trial_sum = row_sum + v
            # If adding this tile improves (or maintains) worst aspect ratio, add it
            if w >= h:
                row_h = trial_sum / w
                worst = max(max((row_h * w / r, r / (row_h * w)) for r in trial if r > 0))
                if row:
                    prev_h = row_sum / w
                    prev_worst = max(max((prev_h * w / r, r / (prev_h * w)) for r in row if r > 0))
                    if worst > prev_worst and len(row) > 0:
                        # Commit current row
                        row_h = row_sum / w
                        cx = x
                        for r in row:
                            rw = r / row_sum * w
                            rects.append((cx, y, rw, row_h))
                            cx += rw
                        y += row_h
                        h -= row_h
                        row = []
                        row_sum = 0.0
                        continue
            else:
                row_w = trial_sum / h
                worst = max(max((row_w * h / r, r / (row_w * h)) for r in trial if r > 0))
                if row:
                    prev_w = row_sum / h
                    prev_worst = max(max((prev_w * h / r, r / (prev_w * h)) for r in row if r > 0))
                    if worst > prev_worst and len(row) > 0:
                        row_w = row_sum / h
                        cy = y
                        for r in row:
                            rh = r / row_sum * h
                            rects.append((x, cy, row_w, rh))
                            cy += rh
                        x += row_w
                        w -= row_w
                        row = []
                        row_sum = 0.0
                        continue
            row.append(v)
            row_sum += v
            remaining.pop(0)

        # Commit final row
        if row:
            if w >= h:
                row_h = row_sum / w if w > 0 else 0
                cx = x
                for r in row:
                    rw = (r / row_sum * w) if row_sum > 0 else 0
                    rects.append((cx, y, rw, row_h))
                    cx += rw
            else:
                row_w = row_sum / h if h > 0 else 0
                cy = y
                for r in row:
                    rh = (r / row_sum * h) if row_sum > 0 else 0
                    rects.append((x, cy, row_w, rh))
                    cy += rh
        return rects

    normed = [v / total for v in values]
    rects = _squarify(normed, 0, 0, 1, 1)

    # Colour by value (log scale for contrast)
    cmap = plt.colormaps["YlOrRd"]
    log_vals = np.log1p(values)
    norm = plt.Normalize(log_vals.min(), log_vals.max())

    config.CHART_DIR.mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(13, 8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.set_axis_off()

    for i, (rx, ry, rw, rh) in enumerate(rects):
        if i >= len(labels):
            break
        color = cmap(norm(log_vals[i]))
        rect = plt.Rectangle((rx, ry), rw, rh, facecolor=color,
                              edgecolor="white", linewidth=1.5)
        ax.add_patch(rect)
        # Only label if tile is large enough to read
        if rw > 0.04 and rh > 0.03:
            fontsize = max(6, min(11, int(rw * rh * 800)))
            ax.text(rx + rw / 2, ry + rh / 2,
                    f"{labels[i]}\n{values[i]}",
                    ha="center", va="center",
                    fontsize=fontsize, fontweight="bold",
                    color="black" if norm(log_vals[i]) < 0.65 else "white",
                    wrap=True)

    ax.set_title("World Cup finals appearances by nation (top 30)", fontsize=14, pad=12)
    fig.tight_layout()
    path = config.CHART_DIR / "appearances_treemap.png"
    fig.savefig(path, dpi=120)
    plt.close(fig)
    log.info("  M3      treemap -> %s", path.name)
    return path


def run_m3_charts(conn: sqlite3.Connection) -> list[dict]:
    """Compute the four M3 analytical charts and return [{title, chart_path}]."""
    return [
        {
            "title": "Host-nation advantage, adjusted for team strength",
            "chart_path": _m3_bootstrap_host_advantage(conn),
        },
        {
            "title": "Goals per match — OLS trend with prediction interval",
            "chart_path": _m3_goals_trend_ols(conn),
        },
        {
            "title": "Goals per match by era (small multiples)",
            "chart_path": _m3_era_small_multiples(conn),
        },
        {
            "title": "Finals appearances by nation (treemap)",
            "chart_path": _m3_treemap_appearances(conn),
        },
    ]


if __name__ == "__main__":
    config.setup_logging()
    run()

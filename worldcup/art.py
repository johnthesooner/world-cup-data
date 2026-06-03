"""Generative data-art over the World Cup finals.

Three pieces, all driven entirely by the match data already in the database --
no decoration is invented, every mark is a real event:

  * "The Heartbeat of the World Cup" -- every goal as a glowing petal in a
    polar bloom (angle = minute, ring = year, colour = confederation). Static
    PNG poster plus a hoverable, legend-toggleable Plotly HTML twin.
  * "Rivers of Strength" -- a streamgraph of the leading nations' Elo ratings
    flowing across every tournament from 1930 to today.
  * "Constellation of Champions" -- each World Cup title as a star on a clock of
    history, a nation's titles wired into its own constellation.

All World Cup goals are read through the `wc_goals` view (the blessed 1:1 join;
see sql/schema.sql) and every builder accepts an optional sqlite3 connection so
it is testable against an in-memory fixture. Run headless:

    python -m worldcup.art        # writes all pieces to charts/ and reports/

or via the CLI: `worldcup art` (with `--no-png` / `--no-html`).
"""

from __future__ import annotations

import logging
import sqlite3
from contextlib import nullcontext
from typing import Any

import matplotlib

matplotlib.use("Agg")  # headless: write files, never open a window
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb, to_rgba

from . import config
from .build_db import ensure_db

log = logging.getLogger(__name__)

# --- shared styling -------------------------------------------------------
BG = "#070710"            # deep blue-black background
INK = "#e9ecf5"           # near-white text
FAINT = "#3a3a55"         # gridline ink

# Confederation palettes. "vivid" glows on black; "cb" is the colour-blind-safe
# Okabe-Ito set for when the piece will be presented or printed.
PALETTES = {
    "vivid": {
        "UEFA": "#4cc9f0", "CONMEBOL": "#ffd60a", "CONCACAF": "#f72585",
        "CAF": "#80ed99", "AFC": "#ff8500", "OFC": "#c77dff",
    },
    "cb": {  # Okabe-Ito
        "UEFA": "#56b4e9", "CONMEBOL": "#e69f00", "CONCACAF": "#cc79a7",
        "CAF": "#009e73", "AFC": "#d55e00", "OFC": "#f0e442",
    },
}
UNKNOWN_COLOR = "#8d99ae"

# --- heartbeat geometry ---------------------------------------------------
INNER_R = 1.4             # core radius (earliest year lands here)
OUTER_R = 10.0            # rim radius (latest year)
ET_R = OUTER_R + 1.6      # outer annulus for stoppage / extra-time goals
REG_MINUTES = 90.0        # one full sweep == 90 minutes of regulation

# All World Cup goals, via the blessed 1:1 view (sql/schema.sql :: wc_goals).
GOALS_SQL = """
SELECT minute, penalty, own_goal, scorer, team,
       home_team, away_team, home_score, away_score, city, country,
       year, confederation AS confed
FROM wc_goals
WHERE minute IS NOT NULL
ORDER BY year
"""


def _open(conn):
    """Yield a usable connection: the caller's, or a fresh read-only one."""
    if conn is not None:
        return nullcontext(conn)
    ensure_db()
    return sqlite3.connect(config.readonly_dsn(), uri=True)


def _fetch(conn=None) -> list[sqlite3.Row]:
    with _open(conn) as c:
        c.row_factory = sqlite3.Row
        return c.execute(GOALS_SQL).fetchall()


def _theta(minute: np.ndarray) -> np.ndarray:
    """Goal minute -> angle (radians). One regulation match == one full sweep."""
    return 2.0 * np.pi * (np.clip(minute, 1, None) / REG_MINUTES)


def _desat(color: str, amt: float = 0.6) -> tuple:
    """Blend a colour toward neutral grey -- used to dim extra-time goals."""
    r, g, b = to_rgb(color)
    return tuple((1 - amt) * c + amt * 0.55 for c in (r, g, b))


def _geometry(rows, *, seed: int, radius_mode: str, palette: str) -> dict:
    """Map goal rows to polar coordinates, shared by both heartbeat builders.

    radius_mode: "year" places each tournament proportionally on the time axis
    (early editions huddle near the core); "rank" gives every tournament an
    equal-width ring so the sparse 1930s-50s editions get visual presence.
    """
    colors_map = PALETTES.get(palette, PALETTES["vivid"])
    minute = np.array([r["minute"] for r in rows], dtype=float)
    year = np.array([r["year"] for r in rows], dtype=float)
    rng = np.random.default_rng(seed)

    years = np.unique(year)
    if radius_mode == "rank":
        idx = {y: i for i, y in enumerate(years)}
        norm = np.array([idx[y] for y in year]) / max(len(years) - 1, 1)

        def base_r(y):
            return INNER_R + (idx[y] / max(len(years) - 1, 1)) * (OUTER_R - INNER_R)
    else:
        y0, y1 = years.min(), years.max()
        norm = (year - y0) / max(y1 - y0, 1)

        def base_r(y):
            return INNER_R + ((y - y0) / max(y1 - y0, 1)) * (OUTER_R - INNER_R)

    band = 0.18 + 0.22 * norm
    radius = INNER_R + norm * (OUTER_R - INNER_R) + rng.uniform(-1, 1, minute.shape) * band

    # Extra time lives in its own outer annulus -- "beyond the whistle".
    et = minute > REG_MINUTES
    radius = np.where(et, ET_R + rng.uniform(-0.35, 0.35, minute.shape), radius)

    confed = np.array([r["confed"] or "?" for r in rows])
    base_color = np.array([colors_map.get(c, UNKNOWN_COLOR) for c in confed])
    return {
        "minute": minute, "year": year, "confed": confed,
        "theta_rad": _theta(minute), "theta_deg": np.degrees(_theta(minute)),
        "radius": radius, "et": et,
        "penalty": np.array([bool(r["penalty"]) for r in rows]),
        "own_goal": np.array([bool(r["own_goal"]) for r in rows]),
        "color": base_color, "colors_map": colors_map, "base_r": base_r,
        "years": years,
    }


# ── 1. The Heartbeat (static poster) ──────────────────────────────────────
def build(out_path=None, *, conn=None, seed: int = 7,
          radius_mode: str = "year", palette: str = "vivid"):
    """Render the goal bloom to a poster-resolution PNG. Returns the path."""
    rows = _fetch(conn)
    g = _geometry(rows, seed=seed, radius_mode=radius_mode, palette=palette)
    theta, radius = g["theta_rad"], g["radius"]
    reg = ~g["et"]

    fig = plt.figure(figsize=(13, 13), dpi=300)
    fig.patch.set_facecolor(BG)
    ax: Any = fig.add_subplot(projection="polar")  # PolarAxes; Any keeps mypy off its extra API
    ax.set_facecolor(BG)
    ax.set_theta_zero_location("N")   # kickoff (0') at 12 o'clock
    ax.set_theta_direction(-1)        # clock runs clockwise

    # Faint tournament rings (orientation only -- no radial spokes, which the
    # eye otherwise misreads as structure that isn't in the data).
    ring_years = [y for y in (1950, 1970, 1990, 2010) if y in g["years"]]
    for yr in ring_years:
        rr = g["base_r"](yr)
        circ = np.linspace(0, 2 * np.pi, 240)
        ax.plot(circ, np.full_like(circ, rr), color=FAINT, lw=0.5, alpha=0.6, zorder=0)

    # Minute labels + short ticks at the rim (not full-length spokes).
    for m in (15, 30, 45, 60, 75, 90):
        a = 2 * np.pi * (m / REG_MINUTES)
        ax.plot([a, a], [ET_R + 0.9, ET_R + 1.3], color=FAINT, lw=0.8, zorder=1)
        ax.text(a, ET_R + 1.9, f"{m}'", color=INK, alpha=0.6,
                ha="center", va="center", fontsize=11)

    # The bloom: layered scatter fakes additive glow. Dense overlaps -> light.
    for size, alpha in ((150, 0.05), (60, 0.08), (20, 0.16), (6, 0.70)):
        ax.scatter(theta[reg], radius[reg], s=size, c=g["color"][reg],
                   alpha=alpha, edgecolors="none", zorder=2)
    # Extra-time goals: same petals, desaturated, in the outer annulus.
    et_colors = np.array([_desat(c) for c in g["color"][g["et"]]]) if g["et"].any() \
        else np.empty((0, 3))
    if g["et"].any():
        ax.scatter(theta[g["et"]], radius[g["et"]], s=14, c=et_colors,
                   alpha=0.55, edgecolors="none", zorder=2)
        circ = np.linspace(0, 2 * np.pi, 240)
        ax.plot(circ, np.full_like(circ, ET_R), color=FAINT, lw=0.5,
                ls=(0, (2, 4)), alpha=0.7, zorder=1)
        ax.text(np.pi, ET_R, "stoppage + extra time", color=INK, alpha=0.4,
                ha="center", va="center", fontsize=7.5,
                bbox=dict(boxstyle="round,pad=0.2", fc=BG, ec="none", alpha=0.8))

    # Penalties: hollow rings so they read against the glow.
    pen = g["penalty"]
    ax.scatter(theta[pen], radius[pen], s=22, facecolors="none",
               edgecolors="white", linewidths=0.6, alpha=0.85, zorder=3)

    # Radius anchors: earliest year at the core, latest at the rim.
    lo, hi = int(g["years"].min()), int(g["years"].max())
    for yv in (lo, hi):
        ax.text(np.pi * 1.16, g["base_r"](yv), str(yv), color=INK, alpha=0.55,
                ha="center", va="center", fontsize=8,
                bbox=dict(boxstyle="round,pad=0.15", fc=BG, ec="none", alpha=0.7))

    ax.set_ylim(0, ET_R + 2.6)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["polar"].set_visible(False)
    ax.grid(False)

    fig.text(0.5, 0.965, "THE HEARTBEAT OF THE WORLD CUP", color=INK,
             ha="center", va="top", fontsize=26, fontweight="bold")
    fig.text(0.5, 0.928,
             f"{len(rows):,} goals, {lo}–{hi}  ·  angle = minute scored  ·  "
             "ring = tournament year  ·  colour = confederation",
             color=INK, ha="center", va="top", fontsize=12, alpha=0.7)

    order = sorted(g["colors_map"], key=lambda c: -(g["confed"] == c).sum())
    handles = [plt.Line2D([0], [0], marker="o", linestyle="", markersize=9,
                          markerfacecolor=to_rgba(g["colors_map"][c]),
                          markeredgecolor="none",
                          label=f"{c} ({int((g['confed'] == c).sum())})")
               for c in order if (g["confed"] == c).any()]
    leg = ax.legend(handles=handles, loc="lower center",
                    bbox_to_anchor=(0.5, -0.075), ncol=6, frameon=False,
                    labelcolor=INK, fontsize=9.5, handletextpad=0.35,
                    columnspacing=1.2)
    for t in leg.get_texts():
        t.set_alpha(0.85)

    fig.text(0.5, 0.022,
             "hollow rings = penalties  ·  dimmed outer band = stoppage & "
             "extra time  ·  data: martj42/international_results",
             color=INK, ha="center", va="bottom", fontsize=9, alpha=0.45)

    out_path = out_path or (config.CHART_DIR / "world_cup_heartbeat.png")
    config.CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=BG, bbox_inches="tight", pad_inches=0.4)
    plt.close(fig)
    log.info("Wrote %s (%d goals)", out_path, len(rows))
    return out_path


# ── 2. The Heartbeat (interactive Plotly twin) ────────────────────────────
def build_interactive(out_path=None, *, conn=None, seed: int = 7,
                      radius_mode: str = "year", palette: str = "vivid"):
    """Render the bloom as a self-contained interactive Plotly HTML poster.

    Every petal is hoverable (scorer, matchup, score, venue) and the
    confederation legend toggles -- click "CONMEBOL" to watch South America's
    goals alone, double-click to isolate.
    """
    import plotly.graph_objects as go  # noqa: PLC0415

    rows = _fetch(conn)
    g = _geometry(rows, seed=seed, radius_mode=radius_mode, palette=palette)
    minute, year = g["minute"], g["year"]
    theta_deg, radius = g["theta_deg"], g["radius"]
    penalty, own_goal, confed = g["penalty"], g["own_goal"], g["confed"]

    def hover(i: int) -> str:
        r = rows[i]
        tag = " (pen)" if penalty[i] else (" (o.g.)" if own_goal[i] else "")
        return (
            f"<b>{r['scorer']}{tag}</b> &nbsp;{int(minute[i])}'<br>"
            f"{r['home_team']} {r['home_score']}–{r['away_score']} "
            f"{r['away_team']}<br>"
            f"<span style='color:#9aa3b8'>{r['city']}, {r['country']} "
            f"&middot; {int(year[i])} &middot; {r['confed']}</span>"
        )

    customdata = [hover(i) for i in range(len(rows))]
    fig = go.Figure()
    order = sorted(g["colors_map"], key=lambda c: -(confed == c).sum())
    for c in order:
        mask = confed == c
        if not mask.any():
            continue
        color = g["colors_map"][c]
        idx = np.flatnonzero(mask)
        fig.add_trace(go.Scatterpolar(  # soft halo (no legend, no hover)
            r=radius[mask], theta=theta_deg[mask], mode="markers",
            legendgroup=c, showlegend=False, hoverinfo="skip",
            marker=dict(size=15, color=color, opacity=0.06, line=dict(width=0)),
        ))
        fig.add_trace(go.Scatterpolar(  # bright core (legend + hover)
            r=radius[mask], theta=theta_deg[mask], mode="markers",
            legendgroup=c, name=f"{c} ({int(mask.sum())})",
            customdata=[customdata[i] for i in idx],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(size=6, color=color, opacity=0.8, line=dict(width=0)),
        ))
    # Penalties as hollow rings on top (no extra tooltip; the core has it).
    pen = penalty
    if pen.any():
        fig.add_trace(go.Scatterpolar(
            r=radius[pen], theta=theta_deg[pen], mode="markers",
            name="penalty", showlegend=True, hoverinfo="skip",
            marker=dict(size=9, color="rgba(0,0,0,0)",
                        line=dict(width=1.1, color="white")),
        ))

    lo, hi = int(g["years"].min()), int(g["years"].max())
    minute_ticks = [15, 30, 45, 60, 75, 90]
    fig.update_layout(
        paper_bgcolor=BG, plot_bgcolor=BG,
        font=dict(color=INK, family="DejaVu Sans, Arial"),
        title=dict(
            text="THE HEARTBEAT OF THE WORLD CUP<br>"
                 f"<span style='font-size:13px;color:#9aa3b8'>{len(rows):,} "
                 f"goals, {lo}–{hi} &middot; angle = minute scored &middot; "
                 "ring = tournament year &middot; hover a goal &middot; click a "
                 "confederation to isolate it</span>",
            x=0.5, xanchor="center", font=dict(size=24),
        ),
        polar=dict(
            bgcolor=BG,
            radialaxis=dict(showticklabels=False, showgrid=True, gridcolor=FAINT,
                            gridwidth=0.4, showline=False, range=[0, ET_R + 1.2]),
            angularaxis=dict(
                rotation=90, direction="clockwise", tickmode="array",
                tickvals=[m / REG_MINUTES * 360 for m in minute_ticks],
                ticktext=[f"{m}'" for m in minute_ticks],
                gridcolor=FAINT, gridwidth=0.4, linecolor=FAINT,
                tickfont=dict(color=INK, size=12)),
        ),
        legend=dict(orientation="h", yanchor="bottom", y=-0.08, xanchor="center",
                    x=0.5, font=dict(color=INK, size=11), itemsizing="constant"),
        margin=dict(l=40, r=40, t=110, b=60),
        hoverlabel=dict(bgcolor="#11111f", bordercolor=FAINT,
                        font=dict(color=INK, size=12)),
    )

    out_path = out_path or (config.REPORTS_DIR / "world_cup_heartbeat.html")
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(out_path), include_plotlyjs=True, full_html=True,
                   config={"displayModeBar": False})
    log.info("Wrote %s (%d goals)", out_path, len(rows))
    return out_path


# ── 3. Rivers of Strength (Elo streamgraph) ───────────────────────────────
ELO_SQL = """
WITH e AS (
    SELECT home_team AS team, home_elo_post AS elo, match_date AS d FROM elo_history
    UNION ALL
    SELECT away_team AS team, away_elo_post AS elo, match_date AS d FROM elo_history
)
SELECT CAST(strftime('%Y', d) AS INTEGER) AS year, team, MAX(elo) AS elo
FROM e GROUP BY year, team
"""


def build_elo_river(out_path=None, *, conn=None, top: int = 12, floor: float = 1300.0):
    """A wiggle streamgraph of the strongest nations' Elo across the editions."""
    with _open(conn) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(ELO_SQL).fetchall()

    years = sorted({r["year"] for r in rows})
    peak: dict[str, float] = {}
    series: dict[tuple, float] = {}
    for r in rows:
        series[(r["team"], r["year"])] = r["elo"]
        peak[r["team"]] = max(peak.get(r["team"], 0), r["elo"])
    teams = sorted(peak, key=lambda t: -peak[t])[:top]
    # Order bands by the year a team first appears, so rivers braid by era.
    teams.sort(key=lambda t: min(y for (tt, y) in series if tt == t))

    x = np.array(years, dtype=float)
    bands = [np.array([max(series.get((t, y), floor) - floor, 0.0) for y in years])
             for t in teams]
    cmap = plt.get_cmap("turbo")(np.linspace(0.05, 0.95, len(teams)))

    fig, ax = plt.subplots(figsize=(15, 9), dpi=300)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.stackplot(x, bands, colors=cmap, baseline="wiggle", alpha=0.92,
                 edgecolor=BG, linewidth=0.4)

    # Label each river at its strongest point.
    cumulative = np.zeros_like(x)
    total = np.sum(bands, axis=0)
    offset = -total / 2.0  # wiggle baseline centres the stack
    for band, name in zip(bands, teams, strict=True):
        centre = offset + cumulative + band / 2.0
        j = int(np.argmax(band))
        if band[j] > 0:
            ax.text(x[j], centre[j], name, color="white", fontsize=9.5,
                    ha="center", va="center", fontweight="bold", alpha=0.95,
                    path_effects=None)
        cumulative = cumulative + band

    ax.set_xlim(x.min(), x.max())
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(colors=INK)
    ax.set_xticks(years[::2])
    ax.set_xticklabels([str(y) for y in years[::2]], color=INK, alpha=0.7,
                       fontsize=9, rotation=45)
    fig.text(0.5, 0.95, "RIVERS OF STRENGTH", color=INK, ha="center",
             fontsize=26, fontweight="bold")
    fig.text(0.5, 0.905,
             f"the {len(teams)} strongest nations by Elo, flowing across every "
             f"World Cup {int(x.min())}–{int(x.max())}  ·  band width = Elo "
             f"above {int(floor)}",
             color=INK, ha="center", fontsize=12, alpha=0.7)
    fig.text(0.5, 0.04, "Elo computed from all international matches up to each "
             "tournament  ·  data: martj42/international_results",
             color=INK, ha="center", fontsize=9, alpha=0.45)

    out_path = out_path or (config.CHART_DIR / "world_cup_elo_rivers.png")
    config.CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=BG, bbox_inches="tight", pad_inches=0.3)
    plt.close(fig)
    log.info("Wrote %s (%d nations)", out_path, len(teams))
    return out_path


# ── 4. Constellation of Champions ─────────────────────────────────────────
CHAMP_SQL = "SELECT year, champion FROM known_champions ORDER BY year"


def build_constellation(out_path=None, *, conn=None, seed: int = 11):
    """Each World Cup title is a star on a clock of history; a nation's titles
    are wired into its own constellation."""
    with _open(conn) as c:
        c.row_factory = sqlite3.Row
        champs = c.execute(CHAMP_SQL).fetchall()
    if not champs:
        raise ValueError("no champions found")

    years = [r["year"] for r in champs]
    y0, y1 = min(years), max(years)
    titles: dict[str, list[int]] = {}
    for r in champs:
        titles.setdefault(r["champion"], []).append(r["year"])
    # Nations get rings ordered by title count (most-crowned nearest the rim).
    nations = sorted(titles, key=lambda n: (len(titles[n]), max(titles[n])))
    ring = {n: INNER_R + 1.2 + i * (OUTER_R - INNER_R - 1.2) / max(len(nations) - 1, 1)
            for i, n in enumerate(nations)}
    palette = plt.get_cmap("turbo")(np.linspace(0.06, 0.94, len(nations)))
    ncolor = dict(zip(nations, palette, strict=True))

    def angle(yr):  # clockwise clock of history, earliest at top
        return np.pi / 2 - 2 * np.pi * (yr - y0) / max(y1 - y0, 1)

    fig = plt.figure(figsize=(13, 13), dpi=300)
    fig.patch.set_facecolor(BG)
    ax: Any = fig.add_subplot(projection="polar")  # PolarAxes; Any keeps mypy off its extra API
    ax.set_facecolor(BG)
    ax.set_theta_zero_location("E")
    ax.set_ylim(0, OUTER_R + 1.6)

    # Faint starfield background (per-star alpha baked into RGBA).
    rng = np.random.default_rng(seed)
    star_rgba = np.ones((700, 4))
    star_rgba[:, 3] = rng.uniform(0.05, 0.3, 700)
    ax.scatter(rng.uniform(0, 2 * np.pi, 700),
               rng.uniform(0, OUTER_R + 1.4, 700),
               s=rng.uniform(0.5, 4, 700), c=star_rgba,
               edgecolors="none", zorder=0)

    # Decade clock labels around the rim.
    for yr in range(1930, y1 + 1, 10):
        a = angle(yr)
        ax.text(a, OUTER_R + 1.25, f"{yr}", color=INK, alpha=0.45,
                ha="center", va="center", fontsize=9)

    # Each nation: connect its titles chronologically into a constellation.
    for n in nations:
        col = ncolor[n]
        ys = sorted(titles[n])
        ang = [angle(y) for y in ys]
        rad = [ring[n] for _ in ys]
        # Wire consecutive titles along the nation's ring (an orbital arc),
        # rather than a chord through the centre -- keeps the field untangled.
        for a0, a1 in zip(ang[:-1], ang[1:], strict=True):
            arc = np.linspace(a0, a1, 60)
            ax.plot(arc, np.full_like(arc, ring[n]), color=col, lw=1.1,
                    alpha=0.6, zorder=2)
        for size, alpha in ((420, 0.10), (150, 0.18), (40, 0.9)):
            ax.scatter(ang, rad, s=size * (0.6 + 0.12 * len(ys)), color=[col],
                       alpha=alpha, edgecolors="none", zorder=3)
        # Nation label with its title count, seated at the mean angle.
        ma = np.arctan2(np.mean(np.sin(ang)), np.mean(np.cos(ang)))
        ax.text(ma, ring[n] + 0.55, f"{n} · {len(ys)}", color="white",
                fontsize=8.5 + 0.7 * len(ys), ha="center", va="center",
                fontweight="bold", alpha=0.95, zorder=4)

    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["polar"].set_visible(False)
    ax.grid(False)

    fig.text(0.5, 0.96, "CONSTELLATION OF CHAMPIONS", color=INK, ha="center",
             va="top", fontsize=25, fontweight="bold")
    fig.text(0.5, 0.925,
             f"every World Cup title, {y0}–{y1}  ·  angle = year  ·  ring & "
             "colour = nation  ·  star size grows with titles won",
             color=INK, ha="center", va="top", fontsize=12, alpha=0.7)
    fig.text(0.5, 0.03, "canonical champions (the 1950 round-robin honoured, "
             "not the final-match heuristic)  ·  data: worldcup/reference.py",
             color=INK, ha="center", va="bottom", fontsize=9, alpha=0.45)

    out_path = out_path or (config.CHART_DIR / "world_cup_constellation.png")
    config.CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=BG, bbox_inches="tight", pad_inches=0.4)
    plt.close(fig)
    log.info("Wrote %s (%d nations, %d titles)", out_path, len(nations), len(champs))
    return out_path


def build_all(*, no_png: bool = False, no_html: bool = False) -> list:
    """Build every art piece; returns the written paths."""
    paths = []
    if not no_png:
        paths += [build(), build_elo_river(), build_constellation()]
    if not no_html:
        paths.append(build_interactive())
    return paths


def main() -> None:
    config.setup_logging()
    for p in build_all():
        print(f"Wrote {p}")


if __name__ == "__main__":
    main()

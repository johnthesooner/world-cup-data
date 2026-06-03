"""Generative data-art: "The Heartbeat of the World Cup".

Every goal ever scored in a FIFA World Cup finals (1930-present) becomes one
glowing petal in a single polar bloom. The piece is driven entirely by the
match data already in the database -- no decoration is invented:

    angle   = the MINUTE the goal was scored (a 90' clock; kickoff at the top,
              sweeping clockwise). Stoppage time and extra time form a faint
              outer halo so they read as "beyond the whistle".
    radius  = the YEAR of the tournament (1930 near the core -> the latest
              edition at the rim), so each World Cup is its own ring.
    colour  = the CONFEDERATION of the scoring team.
    glow    = density. Where many goals share a minute the petals overlap and
              the bloom brightens, exposing football's real rhythm: the surge
              before half-time and the eruption at full time.

Run headless and write a poster-resolution PNG to charts/:

    python -m worldcup.art

It reads the database read-only and never touches the pipeline, so it is safe
to run alongside the normal `worldcup` report build.
"""

from __future__ import annotations

import logging
import sqlite3

import matplotlib

matplotlib.use("Agg")  # headless: write files, never open a window
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgba

from . import config
from .build_db import ensure_db

log = logging.getLogger(__name__)

# Goals scored in World Cup finals matches, with the scoring side's
# confederation. We join through the curated world_cup_matches table (the
# 964-match source of truth) rather than the friendlies-inclusive `matches`
# table, whose non-unique fixture keys would fan the goal rows out ~10x.
GOALS_SQL = """
SELECT g.minute        AS minute,
       g.penalty       AS penalty,
       g.own_goal      AS own_goal,
       g.scorer        AS scorer,
       g.team          AS team,
       m.home_team     AS home_team,
       m.away_team     AS away_team,
       m.home_score    AS home_score,
       m.away_score    AS away_score,
       m.city          AS city,
       m.country       AS country,
       CAST(substr(g.match_date, 1, 4) AS INT) AS year,
       d.confederation AS confed
FROM goals g
JOIN world_cup_matches m
  ON g.match_date = m.match_date
 AND g.home_team  = m.home_team
 AND g.away_team  = m.away_team
LEFT JOIN dim_team d ON g.team = d.team
WHERE g.minute IS NOT NULL
"""

# Confederation palette: saturated hues that glow on a near-black ground.
CONFED_COLORS = {
    "UEFA": "#4cc9f0",      # Europe   - ice blue
    "CONMEBOL": "#ffd60a",  # S.America - gold
    "CONCACAF": "#f72585",  # N.America - magenta
    "CAF": "#80ed99",       # Africa   - green
    "AFC": "#ff8500",       # Asia     - orange
    "OFC": "#c77dff",       # Oceania  - violet
}
UNKNOWN_COLOR = "#8d99ae"

BG = "#070710"            # deep blue-black background
INK = "#e9ecf5"           # near-white text
FAINT = "#3a3a55"         # gridline ink

INNER_R = 1.4             # core radius (year 1930 lands here)
OUTER_R = 10.0            # rim radius (latest year)
REG_MINUTES = 90.0        # one full sweep == 90 minutes of regulation


def _fetch() -> list[sqlite3.Row]:
    ensure_db()
    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(GOALS_SQL).fetchall()


def _theta(minute: np.ndarray) -> np.ndarray:
    """Map a goal minute to an angle in radians.

    Regulation (1-90') sweeps the full circle once. Stoppage/extra time (>90')
    keeps sweeping past 360 deg, i.e. it wraps back over the early minutes --
    intentional: a late goal lands "on top of" the kickoff arc, and we push it
    outward (see _radius) so it reads as an outer halo rather than noise.
    """
    return 2.0 * np.pi * (np.clip(minute, 1, None) / REG_MINUTES)


def _radius(year: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Place each tournament on its own ring, with organic within-ring scatter."""
    y0, y1 = year.min(), year.max()
    norm = (year - y0) / max(y1 - y0, 1)
    base = INNER_R + norm * (OUTER_R - INNER_R)
    # Ring half-width grows slightly outward so dense modern editions breathe.
    band = 0.18 + 0.22 * norm
    return base + rng.uniform(-1.0, 1.0, size=year.shape) * band


def build(out_path=None, *, seed: int = 7):
    """Render the bloom and return the saved path."""
    rows = _fetch()
    minute = np.array([r["minute"] for r in rows], dtype=float)
    year = np.array([r["year"] for r in rows], dtype=float)
    penalty = np.array([bool(r["penalty"]) for r in rows])
    confed = [r["confed"] or "?" for r in rows]

    rng = np.random.default_rng(seed)
    theta = _theta(minute)
    radius = _radius(year, rng)

    # Extra-time goals get nudged outward into a halo beyond the rim.
    halo = minute > REG_MINUTES
    radius = radius + np.where(halo, 0.9, 0.0)

    colors = np.array([CONFED_COLORS.get(c, UNKNOWN_COLOR) for c in confed])

    fig = plt.figure(figsize=(13, 13), dpi=300)
    fig.patch.set_facecolor(BG)
    ax = fig.add_subplot(projection="polar")
    ax.set_facecolor(BG)
    ax.set_theta_zero_location("N")   # kickoff (0') at 12 o'clock
    ax.set_theta_direction(-1)        # clock runs clockwise

    # --- faint scaffolding: minute spokes + a few year rings ----------------
    for m in (15, 30, 45, 60, 75, 90):
        a = 2 * np.pi * (m / REG_MINUTES)
        ax.plot([a, a], [0, OUTER_R + 1.2], color=FAINT, lw=0.6, zorder=0)
        ax.text(a, OUTER_R + 1.7, f"{m}'", color=INK, alpha=0.55,
                ha="center", va="center", fontsize=11)
    label_ang = np.pi * 1.16  # quiet angle (~52') to seat year labels in
    for yr in (1950, 1970, 1990, 2010):
        rr = _radius(np.array([yr]), np.random.default_rng(0))[0]
        circ = np.linspace(0, 2 * np.pi, 240)
        ax.plot(circ, np.full_like(circ, rr), color=FAINT, lw=0.5,
                alpha=0.7, zorder=0)
        ax.text(label_ang, rr, str(yr), color=INK, alpha=0.5, ha="center",
                va="center", fontsize=8,
                bbox=dict(boxstyle="round,pad=0.15", fc=BG, ec="none",
                          alpha=0.7))

    # --- the bloom: layered scatter fakes additive glow ---------------------
    # Four passes per point: a wide soft halo down to a bright core. Where
    # petals overlap the alphas stack toward white, so density == light.
    for size, alpha in ((150, 0.05), (60, 0.08), (20, 0.16), (6, 0.70)):
        ax.scatter(theta, radius, s=size, c=colors, alpha=alpha,
                   edgecolors="none", zorder=2)
    # White-hot core only for penalties -- the highest-pressure goals.
    ax.scatter(theta[penalty], radius[penalty], s=9,
               c="white", alpha=0.7, edgecolors="none", zorder=3)

    ax.set_ylim(0, OUTER_R + 2.6)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.spines["polar"].set_visible(False)
    ax.grid(False)

    # --- typography ---------------------------------------------------------
    fig.text(0.5, 0.965, "THE HEARTBEAT OF THE WORLD CUP",
             color=INK, ha="center", va="top", fontsize=26,
             fontweight="bold", family="DejaVu Sans")
    fig.text(0.5, 0.928,
             f"{len(rows):,} goals, 1930–{int(year.max())}  ·  "
             "angle = minute scored  ·  ring = tournament year  ·  "
             "colour = confederation",
             color=INK, ha="center", va="top", fontsize=12, alpha=0.7)

    # confederation legend, ordered by goals scored
    order = sorted(CONFED_COLORS, key=lambda c: -confed.count(c))
    handles = [plt.Line2D([0], [0], marker="o", linestyle="", markersize=9,
                          markerfacecolor=to_rgba(CONFED_COLORS[c]),
                          markeredgecolor="none",
                          label=f"{c} ({confed.count(c)})") for c in order]
    leg = ax.legend(handles=handles, loc="lower center",
                    bbox_to_anchor=(0.5, -0.075), ncol=6, frameon=False,
                    labelcolor=INK, fontsize=9.5, handletextpad=0.35,
                    columnspacing=1.2)
    for t in leg.get_texts():
        t.set_alpha(0.85)

    fig.text(0.5, 0.022,
             "white cores mark penalties  ·  outer halo = stoppage & "
             "extra time  ·  data: martj42/international_results",
             color=INK, ha="center", va="bottom", fontsize=9, alpha=0.45)

    out_path = out_path or (config.CHART_DIR / "world_cup_heartbeat.png")
    config.CHART_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor=BG, bbox_inches="tight", pad_inches=0.4)
    plt.close(fig)
    log.info("Wrote %s (%d goals)", out_path, len(rows))
    return out_path


def build_interactive(out_path=None, *, seed: int = 7):
    """Render the bloom as a self-contained interactive Plotly HTML poster.

    Same geometry as the static piece, but every petal is hoverable (scorer,
    matchup, score, venue) and the confederation legend toggles -- click
    "CONMEBOL" to watch South America's goals alone, double-click to isolate.
    """
    import plotly.graph_objects as go  # noqa: PLC0415

    rows = _fetch()
    minute = np.array([r["minute"] for r in rows], dtype=float)
    year = np.array([r["year"] for r in rows], dtype=float)
    penalty = np.array([bool(r["penalty"]) for r in rows])
    own_goal = np.array([bool(r["own_goal"]) for r in rows])
    confed = np.array([r["confed"] or "?" for r in rows])

    rng = np.random.default_rng(seed)
    radius = _radius(year, rng) + np.where(minute > REG_MINUTES, 0.9, 0.0)
    # Plotly polar takes theta in degrees; we rotate so 0' sits at the top and
    # the clock runs clockwise (see layout below).
    theta_deg = np.degrees(_theta(minute))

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
    order = sorted(CONFED_COLORS, key=lambda c: -(confed == c).sum())
    for c in order:
        mask = confed == c
        if not mask.any():
            continue
        color = CONFED_COLORS[c]
        # Soft halo (no legend entry, tied to the core via legendgroup).
        fig.add_trace(go.Scatterpolar(
            r=radius[mask], theta=theta_deg[mask], mode="markers",
            legendgroup=c, showlegend=False, hoverinfo="skip",
            marker=dict(size=15, color=color, opacity=0.06,
                        line=dict(width=0)),
        ))
        # Bright core (legend toggle + hover).
        fig.add_trace(go.Scatterpolar(
            r=radius[mask], theta=theta_deg[mask], mode="markers",
            legendgroup=c, name=f"{c} ({int(mask.sum())})",
            customdata=[customdata[i] for i in np.flatnonzero(mask)],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(size=6, color=color, opacity=0.8,
                        line=dict(width=0)),
        ))

    minute_ticks = [15, 30, 45, 60, 75, 90]
    fig.update_layout(
        paper_bgcolor=BG, plot_bgcolor=BG,
        font=dict(color=INK, family="DejaVu Sans, Arial"),
        title=dict(
            text="THE HEARTBEAT OF THE WORLD CUP<br>"
                 f"<span style='font-size:13px;color:#9aa3b8'>"
                 f"{len(rows):,} goals, 1930–{int(year.max())} &middot; "
                 "angle = minute scored &middot; ring = tournament year "
                 "&middot; hover a goal &middot; click a confederation to "
                 "isolate it</span>",
            x=0.5, xanchor="center", font=dict(size=24),
        ),
        polar=dict(
            bgcolor=BG,
            radialaxis=dict(showticklabels=False, showgrid=True,
                            gridcolor=FAINT, gridwidth=0.4, showline=False,
                            range=[0, OUTER_R + 2.6]),
            angularaxis=dict(
                rotation=90, direction="clockwise",
                tickmode="array",
                tickvals=[m / REG_MINUTES * 360 for m in minute_ticks],
                ticktext=[f"{m}'" for m in minute_ticks],
                gridcolor=FAINT, gridwidth=0.4, linecolor=FAINT,
                tickfont=dict(color=INK, size=12),
            ),
        ),
        legend=dict(orientation="h", yanchor="bottom", y=-0.08,
                    xanchor="center", x=0.5,
                    font=dict(color=INK, size=11),
                    itemsizing="constant"),
        margin=dict(l=40, r=40, t=110, b=60),
        hoverlabel=dict(bgcolor="#11111f", bordercolor=FAINT,
                        font=dict(color=INK, size=12)),
    )

    out_path = out_path or (config.REPORTS_DIR / "world_cup_heartbeat.html")
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    # Embed plotly.js so the file is fully self-contained and works offline.
    fig.write_html(str(out_path), include_plotlyjs=True,
                   full_html=True, config={"displayModeBar": False})
    log.info("Wrote %s (%d goals)", out_path, len(rows))
    return out_path


def main() -> None:
    config.setup_logging()
    build()
    build_interactive()


if __name__ == "__main__":
    main()

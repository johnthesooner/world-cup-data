"""Generate the 2026 WC forecast report (Markdown + charts).

This module owns all output concerns for the tournament forecast:
chart rendering, Markdown layout, and the ``generate_forecast`` entry point.
The simulation itself lives in :mod:`worldcup.tournament`.
"""

from __future__ import annotations

import logging
import math
import os
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from . import config
from .models import fit_poisson_dc
from .tournament import load_fixtures, simulate_tournament
from .utils import df_to_markdown

log = logging.getLogger(__name__)

PUBLISHED = config.REPORTS_DIR / "wc2026_forecast.md"

# ── Report copy ───────────────────────────────────────────────────────────────

_INTRO = """\
# 2026 FIFA World Cup — Forecast

Simulated by `worldcup forecast` using a Poisson/Dixon-Coles model fitted on
the last {n_wc} World Cup finals ({years}).  {n_sims:,} Monte Carlo runs, each
simulating all 72 group-stage matches and a seeded 32-team knockout bracket.

**How to read this:** *champion_pct* is the fraction of simulations in which
that team won the tournament.  The probabilities are model outputs, not
official odds.  See methodology notes at the bottom.

*Tournament start: 11 June 2026 · Final: 19 July 2026 · MetLife Stadium, NJ*
"""

_METHODOLOGY = """\
## Methodology notes

- **Model**: Poisson regression + Dixon-Coles τ-correction fitted on the last 8
  World Cups (1994–2022) with exponential time-decay (γ = 0.10/year).
- **Identifiability**: Σ attack parameters = 0, so ratings are relative to the
  average qualifier — not absolute goals-per-game.
- **Debutants** (Curaçao, Haiti, Jordan, Iraq, Uzbekistan, DR Congo, Cabo Verde)
  have no WC finals history and receive the global-mean parameters (attack = 0,
  defense = 0), corresponding to ≈ 1.0 expected goal each on neutral ground.
- **Host advantage**: Mexico, Canada, and the USA receive home-field advantage
  only when listed as the home team at a venue in their own country.
- **Knockout bracket**: standard seeded pairing since the official R32 bracket
  had not been published by FIFA at draw time.  Update
  ``worldcup/tournament.py::_build_knockout_bracket`` when it is.
- **Draws**: extra-time / shootout outcomes are 50/50 coin-flips.
- **Uncertainty**: small-probability events (e.g. Cabo Verde winning) have high
  Monte Carlo variance — treat as order-of-magnitude estimates only.
"""

_PCT_COLS = {"group_advance_pct", "r16_pct", "qf_pct", "sf_pct", "final_pct", "champion_pct"}


# ── Entry point ───────────────────────────────────────────────────────────────

def generate_forecast(
    conn: sqlite3.Connection,
    n_sims: int = 10_000,
    out_path: Path | None = None,
) -> Path:
    """Fit the DC model, run the simulation, write the forecast report.

    Writes, by default:
      - ``reports/wc2026_forecast_rerun.md``
      - ``charts/wc2026_forecast_rerun_championship_probs.png``
      - ``charts/wc2026_forecast_rerun_group_advance.png``

    ``reports/wc2026_forecast.md`` is the forecast published before the tournament
    and scored by :mod:`worldcup.scorecard`, so this refuses to write over it.
    """
    out_path = out_path or config.REPORTS_DIR / "wc2026_forecast_rerun.md"
    if out_path.resolve() == PUBLISHED.resolve():
        raise ValueError(f"{PUBLISHED.name} is the published forecast and must not be overwritten")
    config.REPORTS_DIR.mkdir(exist_ok=True)
    config.CHART_DIR.mkdir(exist_ok=True)

    log.info("  forecast  fitting Poisson-DC model …")
    params = fit_poisson_dc(conn)

    log.info("  forecast  running %s simulations …", f"{n_sims:,}")
    df = simulate_tournament(params, n_sims=n_sims)

    champ_chart = _championship_chart(df, n_sims, config.CHART_DIR / f"{out_path.stem}_championship_probs.png")
    group_chart = _group_advance_chart(df, n_sims, config.CHART_DIR / f"{out_path.stem}_group_advance.png")

    fixtures   = load_fixtures()
    groups_map = fixtures["groups"]

    sections: list[str] = [
        _INTRO.format(n_wc=8, years="1994–2022", n_sims=n_sims),
        _section_championship(df, champ_chart, out_path),
        _section_groups(df, groups_map, group_chart, out_path),
        _METHODOLOGY,
    ]
    out_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    log.info("Forecast written -> %s", out_path)
    return out_path


# ── Report sections ───────────────────────────────────────────────────────────

def _section_championship(
    df: pd.DataFrame, chart_path: Path, out_path: Path
) -> str:
    rel = os.path.relpath(chart_path, out_path.parent)
    table = df_to_markdown(
        df[["team", "group", *list(_PCT_COLS)]].head(48),
        pct_cols=_PCT_COLS,
    )
    return f"## Championship probabilities\n\n![Championship probabilities]({rel})\n\n{table}"


def _section_groups(
    df: pd.DataFrame,
    groups_map: dict,
    chart_path: Path,
    out_path: Path,
) -> str:
    rel = os.path.relpath(chart_path, out_path.parent)
    parts: list[str] = [
        f"## Group-stage qualification probabilities\n\n"
        f"![Group qualification probabilities]({rel})\n"
    ]
    for grp in sorted(groups_map.keys()):
        grp_df = (
            df[df["group"] == grp]
            .sort_values("group_advance_pct", ascending=False)
        )
        parts.append(
            f"### Group {grp}\n\n"
            + df_to_markdown(
                grp_df[["team", "group_advance_pct", "qf_pct", "champion_pct"]],
                pct_cols={"group_advance_pct", "qf_pct", "champion_pct"},
            )
        )
    return "\n\n".join(parts)


# ── Chart helpers ─────────────────────────────────────────────────────────────

def _championship_chart(df: pd.DataFrame, n_sims: int, path: Path) -> Path:
    """Horizontal bar chart of top-20 championship probabilities."""
    top20 = df.head(20)
    fig, ax = plt.subplots(figsize=(11, 6))
    bars = ax.barh(top20["team"][::-1], top20["champion_pct"][::-1] * 100, color="#1a6b3c")
    for bar, pct in zip(bars, top20["champion_pct"][::-1], strict=True):
        ax.text(
            bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
            f"{pct * 100:.1f}%", va="center", fontsize=8,
        )
    ax.set_xlabel("Championship probability (%)")
    ax.set_title(f"2026 World Cup championship probabilities (top 20, n={n_sims:,})")
    ax.grid(True, axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def _group_advance_chart(df: pd.DataFrame, n_sims: int, path: Path) -> Path:
    """Small-multiples chart: group-advance probability for each group."""
    fixtures   = load_fixtures()
    groups     = sorted(fixtures["groups"].keys())
    n_cols     = 4
    n_rows     = math.ceil(len(groups) / n_cols)

    fig, axes = plt.subplots(n_rows, n_cols, figsize=(14, n_rows * 3.2))
    fig.suptitle(f"2026 WC group-advance probability (n={n_sims:,})", fontsize=13)

    for i, grp in enumerate(groups):
        ax     = axes[i // n_cols][i % n_cols]
        grp_df = df[df["group"] == grp].sort_values("group_advance_pct", ascending=False)
        colors = ["#1a6b3c" if j < 2 else "#cc3333" for j in range(len(grp_df))]
        bars   = ax.bar(grp_df["team"], grp_df["group_advance_pct"] * 100, color=colors)
        ax.set_title(f"Group {grp}", fontsize=10)
        ax.set_ylim(0, 105)
        ax.set_ylabel("%", fontsize=8)
        ax.tick_params(axis="x", labelsize=7, rotation=30)
        ax.tick_params(axis="y", labelsize=7)
        ax.grid(True, axis="y", alpha=0.3)
        for bar, pct in zip(bars, grp_df["group_advance_pct"], strict=True):
            ax.text(
                bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                f"{pct * 100:.0f}", ha="center", va="bottom", fontsize=6,
            )

    for j in range(len(groups), n_rows * n_cols):
        axes[j // n_cols][j % n_cols].set_visible(False)

    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path

"""Shared utility functions used by multiple modules in this package."""

from __future__ import annotations

import re

import pandas as pd


def df_to_markdown(df: pd.DataFrame, pct_cols: set[str] | None = None) -> str:
    """Render a DataFrame as a Markdown pipe table.

    Args:
        df:       DataFrame to render.
        pct_cols: Column names to format as percentages (0.0–1.0 → ``"34.5%"``).
                  All other values are rendered via :func:`str`.  ``NaN`` cells
                  render as empty strings.
    """
    if df.empty:
        return "_No rows._"
    pct_cols = pct_cols or set()
    cols = [str(c) for c in df.columns]
    header = "| " + " | ".join(cols) + " |"
    sep    = "| " + " | ".join("---" for _ in cols) + " |"
    rows = []
    for row in df.itertuples(index=False):
        cells = []
        for col, val in zip(cols, row, strict=True):
            if pd.isna(val):
                cells.append("")
            elif col in pct_cols:
                cells.append(f"{float(val) * 100:.1f}%")
            else:
                cells.append(str(val))
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, sep, *rows])


def slug(title: str) -> str:
    """Convert a title string to a filesystem-safe slug for chart filenames.

    Example::

        >>> slug("Goals per match, World Cup finals")
        'goals_per_match_world_cup_finals'
    """
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")

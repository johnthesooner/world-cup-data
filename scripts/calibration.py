"""Generate a reliability diagram for the logistic match predictor.

Out-of-sample skill is measured by 5-fold temporal CV (TimeSeriesSplit) in
``build_match_model``; this script renders the in-sample calibration curve
(predicted probability vs. observed frequency) and prints the headline numbers
for the README. Run from the repo root:

    python scripts/calibration.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from worldcup import config
from worldcup.models import build_match_model

OUT = Path("charts/match_predictor_calibration.png")


def main() -> None:
    conn = sqlite3.connect(config.DB_PATH)
    try:
        res = build_match_model(conn)
    finally:
        conn.close()

    brier = res["brier"]
    cv = res["cv_scores"]
    prob_true = np.asarray(res["calibration"]["prob_true"])
    prob_pred = np.asarray(res["calibration"]["prob_pred"])

    fig, ax = plt.subplots(figsize=(6, 6))
    ax.plot([0, 1], [0, 1], "--", color="#888", label="perfectly calibrated")
    ax.plot(prob_pred, prob_true, "o-", color="#E53935", label="match predictor")
    ax.set_xlabel("Predicted P(home/first-team win)")
    ax.set_ylabel("Observed frequency")
    ax.set_title(
        "Reliability diagram — logistic match predictor\n"
        f"5-fold temporal CV Brier = {brier:.3f} ± {np.std(cv):.3f}"
    )
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, dpi=130)

    print(f"Brier (5-fold temporal CV): {brier:.4f} +/- {np.std(cv):.4f}")
    print("per-fold:", ", ".join(f"{x:.4f}" for x in cv))
    print(f"calibration bins: {len(prob_pred)}")
    print(f"saved: {OUT}")


if __name__ == "__main__":
    main()

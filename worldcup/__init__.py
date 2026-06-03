"""FIFA World Cup analytics — ETL pipeline, SQL analysis, and predictive models.

Typical usage via the ``worldcup`` CLI::

    worldcup build          # download data → SQLite
    worldcup report         # historical analysis + chart gallery
    worldcup forecast       # 2026 WC Monte Carlo simulation
    worldcup predict BRA GER --neutral

Or programmatically::

    import sqlite3
    from worldcup import config, fit_poisson_dc, predict_match

    with sqlite3.connect(config.readonly_dsn(), uri=True) as conn:
        params = fit_poisson_dc(conn)
        print(predict_match(params, "Brazil", "Germany", neutral=True))
"""

from .models import (
    DCParams,
    MatchModelResult,
    MatchPrediction,
    build_match_model,
    compute_elo_ratings,
    fit_poisson_dc,
    predict_match,
    simulate_2026,
)
from .tournament import simulate_tournament
from .validate import DataValidationError, validate

__all__ = [
    # Data types
    "DCParams",
    "MatchModelResult",
    "MatchPrediction",
    # Models
    "build_match_model",
    "compute_elo_ratings",
    "fit_poisson_dc",
    "predict_match",
    "simulate_2026",
    "simulate_tournament",
    # Validation
    "DataValidationError",
    "validate",
]

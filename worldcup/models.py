"""Predictive analytics: ELO ratings, Poisson/Dixon-Coles model,
Monte Carlo tournament simulation, and a temporal-CV logistic match predictor.

Public API
----------
compute_elo_ratings(conn)       -> DataFrame of per-match ELO history (WC only)
fit_poisson_dc(conn)            -> params dict for predict_match / simulate_2026
predict_match(params, h, a, neutral=False)  -> {home_win, draw, away_win, ...}
simulate_2026(params, n_sims)   -> DataFrame of championship probabilities
build_match_model(conn)         -> {model, scaler, brier, cv_scores, calibration}
"""

from __future__ import annotations

import logging
import math
import sqlite3
from typing import TypedDict

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson
from sklearn.calibration import calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler

log = logging.getLogger(__name__)


# ── Public TypedDicts for structured return values ────────────────────────────

class DCParams(TypedDict):
    """Parameters returned by :func:`fit_poisson_dc`."""

    teams:       list[str]     # team names (index aligns to attack/defense arrays)
    attack:      np.ndarray    # attack ratings (Σ = 0 by identifiability constraint)
    defense:     np.ndarray    # defence ratings
    home_adv:    float         # log-scale home-advantage term
    rho:         float         # Dixon-Coles τ low-score correction
    latest_date: str           # ISO date of last training match (decay anchor)


class MatchPrediction(TypedDict):
    """Win/draw/loss probabilities returned by :func:`predict_match`."""

    home_team: str
    away_team: str
    home_win:  float   # P(home wins 90 min)
    draw:      float   # P(draw after 90 min)
    away_win:  float   # P(away wins 90 min)
    exp_home:  float   # expected goals for home team (λ)
    exp_away:  float   # expected goals for away team (μ)


class MatchModelResult(TypedDict):
    """Bundle returned by :func:`build_match_model`."""

    model:       LogisticRegression
    scaler:      StandardScaler
    features:    list[str]
    cv_scores:   list[float]           # per-fold Brier scores
    brier:       float                 # mean CV Brier score
    calibration: dict[str, list[float]]  # prob_true / prob_pred lists

# ── ELO hyper-parameters ──────────────────────────────────────────────────
ELO_INITIAL = 1500.0
ELO_HOME_ADV = 60.0     # rating points added to home team's effective rating
ELO_K_BASE = 20         # K-factor for most matches
ELO_K_LATE = 32         # K-factor for later tournament matches (knockout proxy)

# Goal-difference K multiplier: margin of 0-1 → 1.0, 2 → 1.5, 3+ → 1.75
def _goal_diff_mult(margin: int) -> float:
    if margin <= 1:
        return 1.0
    if margin == 2:
        return 1.5
    return 1.75


def _elo_expected(rating_a: float, rating_b: float) -> float:
    """Expected score for team A vs team B (logistic, 400-point scale)."""
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))


# ── Poisson / Dixon-Coles hyper-parameters ────────────────────────────────
DC_GAMMA = 0.10          # exponential time-decay rate (per year)
DC_RHO_INIT = 0.08       # initial ρ for the τ low-score correction
DC_MAX_GOALS = 9         # truncate score matrix at this value
DC_LAST_N_WC = 8         # number of most-recent World Cup editions to use


# ─────────────────────────────────────────────────────────────────────────
# ELO ratings
# ─────────────────────────────────────────────────────────────────────────

def _walk_elo(conn: sqlite3.Connection) -> tuple[pd.DataFrame, dict[str, float]]:
    """Compute ELO ratings from every international match in chronological order.

    ELO is seeded at ELO_INITIAL for each team's first appearance. Home-field
    advantage adds ELO_HOME_ADV to the home team's effective rating when the
    match is *not* on a neutral ground. The K-factor is ELO_K_LATE for the last
    30 % of matches per World Cup year (a rough knockout-round proxy; the source
    data carries no stage metadata) and ELO_K_BASE otherwise.

    Returns one row per match, with pre/post ratings and an `is_upset` flag
    (favourite lost: expected > 0.60 but lost, or expected < 0.40 but won, both
    from home-team perspective), and each team's rating after the last match.
    """
    df = pd.read_sql_query(
        """
        SELECT match_id, match_date, home_team, away_team,
               home_score, away_score, tournament, neutral
        FROM matches
        ORDER BY match_date, match_id
        """,
        conn,
    )
    df["match_date"] = pd.to_datetime(df["match_date"])

    ratings: dict[str, float] = {}
    rows = []

    # Count WC matches per year to determine the late-tournament threshold
    wc_per_year: dict[int, int] = {}
    for _, row in df[df["tournament"] == "FIFA World Cup"].iterrows():
        y = row["match_date"].year
        wc_per_year[y] = wc_per_year.get(y, 0) + 1
    # running counter for how many WC matches we've seen this year
    wc_year_seen: dict[int, int] = {y: 0 for y in wc_per_year}

    for _, row in df.iterrows():
        h, a = row["home_team"], row["away_team"]
        r_h = ratings.setdefault(h, ELO_INITIAL)
        r_a = ratings.setdefault(a, ELO_INITIAL)

        # Effective ratings for expected-score calculation
        eff_h = r_h + (0.0 if row["neutral"] else ELO_HOME_ADV)
        exp_h = _elo_expected(eff_h, r_a)
        exp_a = 1.0 - exp_h

        # Actual outcome (home perspective)
        hs, as_ = row["home_score"], row["away_score"]
        if hs > as_:
            s_h, s_a = 1.0, 0.0
        elif hs < as_:
            s_h, s_a = 0.0, 1.0
        else:
            s_h, s_a = 0.5, 0.5

        # K-factor: higher for late WC matches (knockout proxy)
        if row["tournament"] == "FIFA World Cup":
            y = row["match_date"].year
            wc_year_seen[y] = wc_year_seen.get(y, 0) + 1
            is_late = wc_year_seen[y] > 0.70 * wc_per_year.get(y, 1)
            k = ELO_K_LATE if is_late else ELO_K_BASE
        else:
            k = ELO_K_BASE

        gd_mult = _goal_diff_mult(abs(hs - as_))
        delta_h = k * gd_mult * (s_h - exp_h)
        delta_a = k * gd_mult * (s_a - exp_a)

        new_r_h = r_h + delta_h
        new_r_a = r_a + delta_a

        is_upset = (exp_h > 0.60 and s_h == 0.0) or (exp_h < 0.40 and s_h == 1.0)
        rows.append({
            "match_date": row["match_date"].date().isoformat(),
            "home_team": h,
            "away_team": a,
            "home_score": int(hs),
            "away_score": int(as_),
            "home_elo_pre": round(r_h, 1),
            "away_elo_pre": round(r_a, 1),
            "home_elo_post": round(new_r_h, 1),
            "away_elo_post": round(new_r_a, 1),
            "exp_home": round(exp_h, 4),
            "is_upset": int(is_upset),
            "tournament": row["tournament"],
            "neutral": int(row["neutral"]),
        })

        ratings[h] = new_r_h
        ratings[a] = new_r_a

    return pd.DataFrame(rows), ratings


def compute_elo_ratings(conn: sqlite3.Connection) -> pd.DataFrame:
    """World Cup finals matches with pre/post ELO; see :func:`_walk_elo`."""
    walked, _ = _walk_elo(conn)
    finals = (
        walked[walked["tournament"] == "FIFA World Cup"]
        .drop(columns=["tournament", "neutral"])
        .reset_index(drop=True)
    )
    log.info("  ELO     computed over %s matches; %s WC rows", f"{len(walked):,}", f"{len(finals):,}")
    return finals


def current_elo_ratings(conn: sqlite3.Connection) -> pd.Series:
    """Each team's ELO after its last match of any kind in the database, highest first."""
    _, ratings = _walk_elo(conn)
    return pd.Series(ratings, name="elo", dtype=float).sort_values(ascending=False)


# ─────────────────────────────────────────────────────────────────────────
# Poisson + Dixon-Coles model
# ─────────────────────────────────────────────────────────────────────────

def _dc_tau(h: int, a: int, lam: float, mu: float, rho: float) -> float:
    """Dixon-Coles τ correction for low scores; 1.0 elsewhere."""
    if h == 0 and a == 0:
        return 1.0 - lam * mu * rho
    if h == 1 and a == 0:
        return 1.0 + lam * rho
    if h == 0 and a == 1:
        return 1.0 + mu * rho
    if h == 1 and a == 1:
        return 1.0 - rho
    return 1.0


def _neg_log_likelihood(
    params: np.ndarray,
    home_idx: np.ndarray,
    away_idx: np.ndarray,
    home_goals: np.ndarray,
    away_goals: np.ndarray,
    weights: np.ndarray,
    n_teams: int,
    neutral_mask: np.ndarray,
) -> float:
    """Negative weighted log-likelihood for Poisson DC model."""
    atk = params[:n_teams]          # attack ratings
    def_ = params[n_teams:2 * n_teams]  # defence ratings (lower = stingier)
    home_adv = params[-2]
    rho = params[-1]

    total = 0.0
    for i in range(len(home_idx)):
        hi, ai = home_idx[i], away_idx[i]
        ha = 0.0 if neutral_mask[i] else home_adv
        lam = math.exp(atk[hi] - def_[ai] + ha)
        mu = math.exp(atk[ai] - def_[hi])
        h_g, a_g = int(home_goals[i]), int(away_goals[i])
        tau = _dc_tau(h_g, a_g, lam, mu, rho)
        if tau <= 0:
            return 1e12  # invalid rho → bail
        ll = (
            poisson.logpmf(h_g, lam)
            + poisson.logpmf(a_g, mu)
            + math.log(tau)
        )
        total -= weights[i] * ll
    return total


def fit_poisson_dc(conn: sqlite3.Connection) -> DCParams:
    """Fit the Poisson + Dixon-Coles model on the last DC_LAST_N_WC World Cups.

    Returns a dict with keys:
      teams       list[str]             — team names (index aligns to arrays)
      attack      np.ndarray            — attack parameters (Σ = 0)
      defense     np.ndarray            — defence parameters
      home_adv    float
      rho         float                 — Dixon-Coles τ-correction
      latest_date str                   — last match date used for decay anchor
    """
    df = pd.read_sql_query(
        """
        SELECT match_date, home_team, away_team, home_score, away_score, neutral
        FROM world_cup_matches
        ORDER BY match_date
        """,
        conn,
    )
    if df.empty:
        raise RuntimeError("No World Cup match data found — run `worldcup build` first.")

    df["match_date"] = pd.to_datetime(df["match_date"])
    years = sorted(df["match_date"].dt.year.unique())
    # Keep only the last DC_LAST_N_WC editions
    keep_years = set(years[-DC_LAST_N_WC:])
    df = df[df["match_date"].dt.year.isin(keep_years)].copy()

    # Time-decay weights anchored to the most-recent match
    t_max = df["match_date"].max()
    df["years_ago"] = (t_max - df["match_date"]).dt.days / 365.25
    df["weight"] = np.exp(-DC_GAMMA * df["years_ago"])

    # Build team index
    teams = sorted(set(df["home_team"]) | set(df["away_team"]))
    t_idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)

    home_idx = df["home_team"].map(t_idx).to_numpy()
    away_idx = df["away_team"].map(t_idx).to_numpy()
    home_goals = df["home_score"].to_numpy(dtype=float)
    away_goals = df["away_score"].to_numpy(dtype=float)
    weights = df["weight"].to_numpy()
    neutral = df["neutral"].to_numpy(dtype=bool)

    # Initial parameters: all zeros for attack/defence, small home_adv, rho~0.08
    x0 = np.zeros(2 * n + 2)
    x0[-2] = 0.3   # home advantage (log scale)
    x0[-1] = DC_RHO_INIT

    # Constraint: Σ attack = 0  (identifiability)
    constraints = [
        {"type": "eq", "fun": lambda x, n=n: np.sum(x[:n])}
    ]
    # Bounds: rho ∈ (-0.5, 0.5) to keep τ > 0 for typical λ,μ
    bounds = (
        [(None, None)] * (2 * n)
        + [(None, None)]   # home_adv: unbounded
        + [(-0.49, 0.49)]  # rho
    )

    log.info("  DC      fitting on %s matches (%s teams) …", f"{len(df):,}", n)
    result = minimize(
        _neg_log_likelihood,
        x0,
        args=(home_idx, away_idx, home_goals, away_goals, weights, n, neutral),
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 1000, "ftol": 1e-9},
    )
    if not result.success:
        log.warning("  DC      optimiser did not fully converge: %s", result.message)

    params = result.x
    return {
        "teams": teams,
        "attack": params[:n],
        "defense": params[n:2 * n],
        "home_adv": float(params[-2]),
        "rho": float(params[-1]),
        "latest_date": t_max.date().isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────
# Match prediction
# ─────────────────────────────────────────────────────────────────────────

def predict_match(
    params: DCParams,
    home: str,
    away: str,
    neutral: bool = False,
) -> MatchPrediction:
    """Predict match outcome using the Poisson DC model.

    Returns a dict with:
      home_win    float   — probability home team wins
      draw        float   — probability of a draw
      away_win    float   — probability away team wins
      exp_home    float   — expected goals for home team
      exp_away    float   — expected goals for away team
      home_team   str
      away_team   str
    """
    teams = params["teams"]
    t_idx = {t: i for i, t in enumerate(teams)}

    if home not in t_idx:
        raise ValueError(f"Unknown team '{home}'. Not in model training data.")
    if away not in t_idx:
        raise ValueError(f"Unknown team '{away}'. Not in model training data.")

    hi, ai = t_idx[home], t_idx[away]
    ha = 0.0 if neutral else params["home_adv"]
    lam = math.exp(params["attack"][hi] - params["defense"][ai] + ha)
    mu = math.exp(params["attack"][ai] - params["defense"][hi])
    rho = params["rho"]

    N = DC_MAX_GOALS
    # Build N×N probability matrix
    prob = np.zeros((N, N))
    for i in range(N):
        for j in range(N):
            prob[i, j] = (
                poisson.pmf(i, lam) * poisson.pmf(j, mu) * _dc_tau(i, j, lam, mu, rho)
            )
    # Normalise (τ can cause slight deviation from 1)
    prob = prob / prob.sum()

    home_win = float(np.tril(prob, -1).sum())  # i > j (home scored more)
    draw = float(np.trace(prob))
    away_win = float(np.triu(prob, 1).sum())   # j > i

    return {
        "home_team": home,
        "away_team": away,
        "home_win": round(home_win, 4),
        "draw": round(draw, 4),
        "away_win": round(away_win, 4),
        "exp_home": round(lam, 3),
        "exp_away": round(mu, 3),
    }


# ─────────────────────────────────────────────────────────────────────────
# Monte Carlo 2026 simulation
# ─────────────────────────────────────────────────────────────────────────

def _simulate_match(params: DCParams, home: str, away: str, neutral: bool = True) -> str:
    """Simulate one match; return the winner (draws go to 50/50 coin-flip)."""
    p = predict_match(params, home, away, neutral=neutral)
    r = np.random.random()
    if r < p["home_win"]:
        return home
    if r < p["home_win"] + p["draw"]:
        # Penalty shootout: 50/50
        return home if np.random.random() < 0.5 else away
    return away


def simulate_2026(
    params: DCParams,
    n_sims: int = 10_000,
    rng_seed: int | None = 42,
) -> pd.DataFrame:
    """Monte Carlo simulation of a 32-team single-elimination World Cup bracket.

    Uses the top 32 teams by their most-recent attack parameter as a proxy for
    current quality (a natural output of the Poisson-DC fit). All matches are
    played on neutral ground. Draws in 90 min go to a 50/50 coin-flip (as in
    real knockout play). Returns a DataFrame sorted by championship probability.

    Columns: team, championships, probability.
    """
    if rng_seed is not None:
        np.random.seed(rng_seed)

    # Top 32 by attack parameter (proxy for current strength)
    teams = params["teams"]
    atk = params["attack"]
    top32 = sorted(zip(atk, teams, strict=True), reverse=True)[:32]
    bracket_teams = [t for _, t in top32]

    if len(bracket_teams) < 2:
        raise ValueError("Need at least 2 teams with model data for simulation.")

    championships: dict[str, int] = {t: 0 for t in bracket_teams}

    for _ in range(n_sims):
        pool = list(bracket_teams)  # copy for this simulation
        np.random.shuffle(pool)
        # Single-elimination: halve the field each round
        while len(pool) > 1:
            next_round = []
            for i in range(0, len(pool), 2):
                if i + 1 < len(pool):
                    winner = _simulate_match(params, pool[i], pool[i + 1], neutral=True)
                else:
                    winner = pool[i]  # bye
                next_round.append(winner)
            pool = next_round
        championships[pool[0]] += 1

    rows = [
        {"team": t, "championships": championships[t], "probability": championships[t] / n_sims}
        for t in bracket_teams
    ]
    return (
        pd.DataFrame(rows)
        .sort_values("probability", ascending=False)
        .reset_index(drop=True)
    )


# ─────────────────────────────────────────────────────────────────────────
# Logistic match predictor with temporal cross-validation
# ─────────────────────────────────────────────────────────────────────────

def _build_rolling_features(df: pd.DataFrame, window: int = 6) -> pd.DataFrame:
    """Compute rolling per-team form features over the last `window` WC matches.

    Features (all computed strictly from pre-match history, no leakage):
      h_wr   home team's recent win rate
      h_gpg  home team's recent goals per game
      h_gcpg home team's recent goals conceded per game
      a_wr   away team's recent win rate
      a_gpg  away team's recent goals per game
      a_gcpg away team's recent goals conceded per game
      wr_diff  h_wr - a_wr
      home_advantage  1 if match is on home soil (neutral=0), else 0
    """
    df = df.sort_values("match_date").reset_index(drop=True)

    # Build a flattened appearance log for fast rolling lookups
    # Each appearance: (match_idx, date, team, gf, ga, win)
    appear_rows = []
    for idx, row in df.iterrows():
        gf_h, ga_h = row["home_score"], row["away_score"]
        gf_a, ga_a = row["away_score"], row["home_score"]
        appear_rows.append((idx, row["match_date"], row["home_team"], gf_h, ga_h, int(gf_h > ga_h)))
        appear_rows.append((idx, row["match_date"], row["away_team"], gf_a, ga_a, int(gf_a > ga_a)))
    app = pd.DataFrame(appear_rows, columns=["match_idx", "match_date", "team", "gf", "ga", "win"])
    app = app.sort_values(["team", "match_date", "match_idx"]).reset_index(drop=True)

    def team_form_before(team: str, before_idx: int, before_date) -> dict:
        """Rolling stats for `team` strictly before `before_idx`."""
        hist = app[
            (app["team"] == team)
            & (
                (app["match_date"] < before_date)
                | ((app["match_date"] == before_date) & (app["match_idx"] < before_idx))
            )
        ].tail(window)
        if hist.empty:
            return {"wr": 0.5, "gpg": 1.2, "gcpg": 1.2}
        return {
            "wr": hist["win"].mean(),
            "gpg": hist["gf"].mean(),
            "gcpg": hist["ga"].mean(),
        }

    feat_rows = []
    for idx, row in df.iterrows():
        h_form = team_form_before(row["home_team"], idx, row["match_date"])
        a_form = team_form_before(row["away_team"], idx, row["match_date"])
        feat_rows.append({
            "h_wr": h_form["wr"],
            "h_gpg": h_form["gpg"],
            "h_gcpg": h_form["gcpg"],
            "a_wr": a_form["wr"],
            "a_gpg": a_form["gpg"],
            "a_gcpg": a_form["gcpg"],
            "wr_diff": h_form["wr"] - a_form["wr"],
            "home_advantage": int(not row["neutral"]),
            "target": int(row["home_score"] > row["away_score"]),  # 1 = home win
        })

    return pd.DataFrame(feat_rows)


def build_match_model(conn: sqlite3.Connection) -> MatchModelResult:
    """Train a logistic regression match predictor with temporal cross-validation.

    Uses rolling 6-match form features computed *strictly before* each match,
    eliminating any look-ahead leakage. Evaluation uses TimeSeriesSplit so that
    each fold trains only on past data and tests on future matches.

    Returns a dict with:
      model        LogisticRegression   — fitted on all data
      scaler       StandardScaler
      cv_scores    list[float]          — per-fold Brier scores
      brier        float                — mean CV Brier score
      calibration  dict                 — {'prob_true': ..., 'prob_pred': ...}
      features     list[str]            — feature column names
    """
    df = pd.read_sql_query(
        """
        SELECT match_date, home_team, away_team, home_score, away_score, neutral
        FROM world_cup_matches
        ORDER BY match_date
        """,
        conn,
    )
    if len(df) < 30:
        raise RuntimeError("Insufficient World Cup match data for modelling.")

    df["match_date"] = pd.to_datetime(df["match_date"])
    feat_df = _build_rolling_features(df)

    feature_cols = ["h_wr", "h_gpg", "h_gcpg", "a_wr", "a_gpg", "a_gcpg",
                    "wr_diff", "home_advantage"]
    X = feat_df[feature_cols].to_numpy()
    y = feat_df["target"].to_numpy()

    tscv = TimeSeriesSplit(n_splits=5)
    cv_briers = []
    held_out_y, held_out_p = [], []

    for train_idx, test_idx in tscv.split(X):
        scaler_cv = StandardScaler()
        X_tr = scaler_cv.fit_transform(X[train_idx])
        X_te = scaler_cv.transform(X[test_idx])
        clf_cv = LogisticRegression(max_iter=500, random_state=42)
        clf_cv.fit(X_tr, y[train_idx])
        proba = clf_cv.predict_proba(X_te)[:, 1]
        cv_briers.append(brier_score_loss(y[test_idx], proba))
        held_out_y.append(y[test_idx])
        held_out_p.append(proba)

    # Final model on all data
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)
    model = LogisticRegression(max_iter=500, random_state=42)
    model.fit(X_scaled, y)

    # Calibration curve on the held-out folds only. Scoring the final model on the
    # matches it was fitted to would make it look better calibrated than it is.
    prob_true, prob_pred = calibration_curve(
        np.concatenate(held_out_y), np.concatenate(held_out_p), n_bins=8, strategy="quantile"
    )

    log.info(
        "  model   logistic CV Brier: %.4f ± %.4f (5-fold temporal)",
        np.mean(cv_briers),
        np.std(cv_briers),
    )

    return {
        "model": model,
        "scaler": scaler,
        "features": feature_cols,
        "cv_scores": cv_briers,
        "brier": float(np.mean(cv_briers)),
        "calibration": {
            "prob_true": prob_true.tolist(),
            "prob_pred": prob_pred.tolist(),
        },
    }

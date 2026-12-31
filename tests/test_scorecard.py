"""Tests for scoring the published 2026 forecast. Offline: both inputs are in the repo."""

from __future__ import annotations

import numpy as np
import pytest

from worldcup import config
from worldcup import scorecard as sc
from worldcup.forecast import PUBLISHED, generate_forecast
from worldcup.models import current_elo_ratings


def test_published_forecast_is_read_as_printed():
    df = sc.load_published_forecast()
    assert len(df) == 48
    top = df.iloc[0]
    assert (top["team"], top["champion_pct"]) == ("Netherlands", 0.115)
    # Every simulated tournament has one champion and 32 qualifiers.
    assert df["champion_pct"].sum() == pytest.approx(1, abs=0.01)
    assert df["group_advance_pct"].sum() == pytest.approx(32, abs=0.05)


def test_saved_ratings_match_the_forecast_model():
    params = sc.load_model_params()
    assert len(params["teams"]) == len(params["attack"]) == len(params["defense"]) == 68
    assert params["attack"].sum() == pytest.approx(0, abs=1e-3)
    assert params["latest_date"] == "2022-12-18"
    # The two teams that never scored are why a refit is not reproducible.
    never_scored = {t for t, a in zip(params["teams"], params["attack"], strict=True) if a < -5}
    assert never_scored == {"China PR", "Trinidad and Tobago"}


def test_group_match_scores_do_not_depend_on_a_refit():
    res = sc.load_results()
    group = res[res["stage"] == "group"].reset_index(drop=True)
    probs = sc.poisson_probs(sc.load_model_params(), group)
    outcome = sc._outcome(group["home_score"], group["away_score"])
    assert sc.ranked_probability_score(probs, outcome).mean() == pytest.approx(0.1640, abs=5e-5)


def test_results_cover_the_whole_tournament():
    res = sc.load_results()
    assert res["stage"].value_counts().to_dict() == {
        "group": 72, "r32": 16, "r16": 8, "qf": 4, "sf": 2, "third_place": 1, "final": 1,
    }
    level = res[(res["stage"] != "group") & (res["home_score"] == res["away_score"])]
    assert (level["shootout_winner"] != "").all()


def test_each_round_is_made_of_the_previous_rounds_winners():
    res = sc.load_results()
    reached = sc.teams_by_stage(res)
    rounds = ["r32", "r16", "qf", "sf", "final"]
    for this, following in zip(rounds, rounds[1:], strict=False):
        winners = {sc._winner(m) for _, m in res[res["stage"] == this].iterrows()}
        assert winners == reached[following]
    assert reached["champion"] == {"Spain"}


def test_forecast_and_results_use_the_same_team_names():
    reached = sc.teams_by_stage(sc.load_results())
    assert reached["group"] == set(sc.load_published_forecast()["team"])


def test_perfect_and_no_skill_forecasts_score_as_expected():
    forecast = sc.load_published_forecast()
    reached = sc.teams_by_stage(sc.load_results())
    perfect, flat = forecast.copy(), forecast.copy()
    for col, stage, _ in sc.STAGES:
        perfect[col] = perfect["team"].isin(reached[stage]).astype(float)
        flat[col] = len(reached[stage]) / 48
    assert (sc.score_stages(perfect, reached)["forecast_brier"] == 0).all()
    assert sc.score_stages(flat, reached)["improvement"].abs().max() < 1e-9


def test_ranked_probability_score_known_values():
    # Certain and right scores 0, certain and one step off 0.5, fully wrong 1.
    certain_win = np.array([[0.0, 0.0, 1.0]] * 3)
    assert sc.ranked_probability_score(certain_win, np.array([2, 1, 0])).tolist() == [0, 0.5, 1]


def test_current_elo_is_the_last_rating_not_the_peak(dc_db):
    from worldcup.models import _walk_elo

    walked, _ = _walk_elo(dc_db)
    ratings = current_elo_ratings(dc_db)
    last = walked[(walked["home_team"] == "Germany") | (walked["away_team"] == "Germany")].iloc[-1]
    side = "home" if last["home_team"] == "Germany" else "away"
    assert ratings["Germany"] == pytest.approx(last[f"{side}_elo_post"], abs=0.06)
    # Brazil lost ground after its best rating, so its current rating must sit below its peak.
    brazil = walked[walked["home_team"] == "Brazil"]["home_elo_pre"].max()
    assert ratings["Brazil"] < brazil


def test_forecast_refuses_to_overwrite_the_published_file(dc_db):
    with pytest.raises(ValueError, match="must not be overwritten"):
        generate_forecast(dc_db, n_sims=1, out_path=PUBLISHED)


def test_link_preview_image_exists_at_the_stated_size():
    page = (config.ROOT / "index.html").read_text(encoding="utf-8")
    assert "https://johnthesooner.github.io/world-cup-data/charts/wc2026_share.png" in page
    png = (config.CHART_DIR / "wc2026_share.png").read_bytes()
    width, height = (int.from_bytes(png[i : i + 4], "big") for i in (16, 20))
    assert f'og:image:width" content="{width}"' in page
    assert f'og:image:height" content="{height}"' in page

"""
Tests for the walk-forward backtest and its comparison with chance.
"""

import random
from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO
from src.utils.backtesting import (
    NO_DIFFERENCE,
    RANDOM_BASELINE,
    chance_expectation,
    evaluate_strategies,
    holm_adjust,
    is_winning,
    random_generator,
    walk_forward,
)


def make_draws(game: str, count: int, seed: int = 1) -> pd.DataFrame:
    """Uniform random draws of the current formula, most recent first."""
    rng = random.Random(seed)
    dates = pd.date_range(end="2026-12-15", periods=count, freq="3D")
    rows = []
    for day in dates:
        numbers = rng.sample(range(1, 51 if game == EUROMILLIONS else 50), 5)
        row = {"date": day.strftime("%Y-%m-%d"), **{f"n{i + 1}": n for i, n in enumerate(numbers)}}
        if game == EUROMILLIONS:
            row["s1"], row["s2"] = rng.sample(range(1, 13), 2)
        else:
            row["lucky"] = rng.randint(1, 10)
        rows.append(row)
    return pd.DataFrame(rows).iloc[::-1].reset_index(drop=True)


@pytest.mark.unit
class TestChance:
    def test_euromillions_expectation_matches_official_odds(self):
        chance = chance_expectation(EUROMILLIONS, date(2026, 12, 15))
        assert chance.main == pytest.approx(0.5)
        assert chance.bonus == pytest.approx(2 * 2 / 12)
        assert chance.win == pytest.approx(1 / 13, rel=0.01)  # "1 chance in 13"

    def test_french_loto_expectation_matches_official_odds(self):
        chance = chance_expectation(FRENCH_LOTO, date(2026, 12, 16))
        assert chance.main == pytest.approx(25 / 49)
        assert chance.bonus == pytest.approx(0.1)
        assert chance.win == pytest.approx(1 / 5.99, rel=0.01)  # "1 chance in 6"

    def test_star_expectation_depends_on_the_era(self):
        assert chance_expectation(EUROMILLIONS, date(2010, 1, 1)).bonus == pytest.approx(4 / 9)

    def test_old_loto_formula_has_no_expectation(self):
        with pytest.raises(ValueError):
            chance_expectation(FRENCH_LOTO, date(2000, 1, 1))

    @pytest.mark.parametrize("game, main, bonus, wins", [
        (EUROMILLIONS, 2, 0, True),
        (EUROMILLIONS, 1, 2, True),
        (EUROMILLIONS, 1, 1, False),
        (EUROMILLIONS, 0, 2, False),
        (FRENCH_LOTO, 2, 0, True),
        (FRENCH_LOTO, 0, 1, True),
        (FRENCH_LOTO, 1, 0, False),
    ])
    def test_is_winning(self, game, main, bonus, wins):
        assert is_winning(game, main, bonus) is wins

    def test_holm_adjust(self):
        assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
        assert holm_adjust([0.5, 0.9]) == pytest.approx([1.0, 1.0])


@pytest.mark.unit
class TestWalkForward:
    def test_generator_never_sees_the_draws_it_is_scored_on(self):
        data = make_draws(EUROMILLIONS, 160)
        ordered_dates = sorted(pd.to_datetime(data["date"]))
        seen = []

        def spy(training, count):
            seen.append((len(training), pd.to_datetime(training["date"]).max()))
            return [((1, 2, 3, 4, 5), (1, 2))] * count

        result = walk_forward(data, EUROMILLIONS, spy, test_draws=30, grids_per_draw=2, refit_every=10)

        assert [length for length, _ in seen] == [130, 140, 150]
        for length, latest in seen:
            assert latest < ordered_dates[length]  # first draw scored with these grids
        assert len(result.main) == 30
        assert result.grids == 60

    def test_training_draws_are_most_recent_first(self):
        data = make_draws(FRENCH_LOTO, 130)

        def check(training, count):
            dates = pd.to_datetime(training["date"]).tolist()
            assert dates == sorted(dates, reverse=True)
            return [((1, 2, 3, 4, 5), (1,))]

        walk_forward(data, FRENCH_LOTO, check, test_draws=10, grids_per_draw=1)

    def test_scores_are_counted_per_grid(self):
        data = make_draws(FRENCH_LOTO, 120)
        data[["n1", "n2", "n3", "n4", "n5", "lucky"]] = [1, 2, 3, 4, 5, 6]
        grids = [((1, 2, 3, 4, 5), (6,)), ((1, 2, 10, 11, 12), (7,)), ((10, 11, 12, 13, 14), (7,))]

        result = walk_forward(data, FRENCH_LOTO, lambda training, count: grids,
                              test_draws=10, grids_per_draw=3)

        assert result.main == pytest.approx([7 / 3] * 10)
        assert result.bonus == pytest.approx([1 / 3] * 10)
        assert result.wins == pytest.approx([2 / 3] * 10)
        assert result.max_score == 6

    def test_last_block_is_clipped_and_grids_are_counted(self):
        data = make_draws(EUROMILLIONS, 125)
        seen = []

        def generate(training, count):
            seen.append(len(training))
            return [((1, 2, 3, 4, 5), (1, 2))] * 3  # not the requested count

        result = walk_forward(data, EUROMILLIONS, generate, test_draws=25, grids_per_draw=5, refit_every=10)
        assert seen == [100, 110, 120]
        assert len(result.main) == 25
        assert result.grids == 75

    def test_requires_enough_training_draws(self):
        with pytest.raises(ValueError, match="not enough draws"):
            walk_forward(make_draws(EUROMILLIONS, 120), EUROMILLIONS,
                         lambda training, count: [], test_draws=50)

    def test_random_generator_respects_the_rules(self):
        training = make_draws(EUROMILLIONS, 5)
        for numbers, stars in random_generator(EUROMILLIONS, random.Random(3))(training, 50):
            assert len(set(numbers)) == 5 and all(1 <= n <= 50 for n in numbers)
            assert len(set(stars)) == 2 and all(1 <= s <= 12 for s in stars)


@pytest.mark.integration
class TestEvaluateStrategies:
    def test_random_baseline_is_not_different_from_chance(self):
        data = make_draws(EUROMILLIONS, 500)
        results = evaluate_strategies(data, EUROMILLIONS, test_draws=300, grids_per_draw=5,
                                      strategies=[])
        row = results.iloc[0]
        assert row["strategy"] == RANDOM_BASELINE
        assert row["expected_score"] == pytest.approx(0.5 + 1 / 3)
        assert abs(row["edge"]) < 0.1
        assert row["verdict"] == NO_DIFFERENCE
        assert row["total_tests"] == 300 and row["total_predictions"] == 1500

    @pytest.mark.parametrize("game", [EUROMILLIONS, FRENCH_LOTO])
    def test_real_strategy_runs_and_is_compared_with_chance(self, game):
        data = make_draws(game, 260)
        results = evaluate_strategies(
            data, game, test_draws=40, grids_per_draw=3, refit_every=10,
            strategies=[("Frequency Analysis", "frequency_strategy")])

        assert set(results["strategy"]) == {"Frequency Analysis", RANDOM_BASELINE}
        row = results[results["strategy"] == "Frequency Analysis"].iloc[0]
        assert row["error"] is None
        assert 0 <= row["p_value"] <= 1
        assert row["p_adjusted"] == pytest.approx(row["p_value"])  # single strategy tested
        assert row["edge"] == pytest.approx(row["avg_score"] - row["expected_score"])
        assert row["verdict"] is not None

    def test_same_seed_gives_same_results(self):
        data = make_draws(FRENCH_LOTO, 220)
        kwargs = dict(test_draws=30, grids_per_draw=3,
                      strategies=[("Mixed Strategy", "mixed_strategy")])
        first = evaluate_strategies(data, FRENCH_LOTO, **kwargs)
        second = evaluate_strategies(data, FRENCH_LOTO, **kwargs)
        pd.testing.assert_frame_equal(first, second)

    def test_failing_strategy_is_reported_and_others_still_run(self):
        data = make_draws(FRENCH_LOTO, 220)
        results = evaluate_strategies(data, FRENCH_LOTO, test_draws=20, grids_per_draw=2,
                                      strategies=[("Broken", "does_not_exist")])
        broken = results[results["strategy"] == "Broken"].iloc[0]
        assert "does_not_exist" in broken["error"]
        assert np.isnan(broken["p_value"])
        assert results.iloc[0]["strategy"] == RANDOM_BASELINE

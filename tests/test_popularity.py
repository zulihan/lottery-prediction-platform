"""
Tests for the popularity estimate, its payout check and the unpopular-grid filter.
"""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, expected_draw_dates
from src.core.popularity import PAYOUT_RANKS
from src.core.popularity import (
    FIT_RANKS,
    Popularity,
    _rank_sensitivities,
    consecutive_pairs,
    estimate_popularity,
    is_birthday_grid,
    least_popular,
    unpopular_generator,
    verify_payouts,
)
from src.core.prizes import PRIZE_TABLES

SHAPES = {EUROMILLIONS: (50, 12, 2), FRENCH_LOTO: (49, 10, 1)}  # numbers, bonus numbers, bonus drawn
NOISE = 0.05  # unexplained spread of the log winners, as seen in the real data


def true_popularity(game: str) -> Popularity:
    """Players favour low numbers, a little more the lucky 7."""
    n_main, n_bonus, _ = SHAPES[game]
    main = np.where(np.arange(1, n_main + 1) <= 31, 1.2, 0.8)
    main[6] = 1.5
    bonus = np.linspace(1.3, 0.7, n_bonus)
    return Popularity(game, main / np.exp(np.log(main).mean()), bonus / np.exp(np.log(bonus).mean()),
                      consecutive=0.85, birthday=1.3, draws=0,
                      first_draw=date(2024, 1, 1), last_draw=date(2024, 1, 1))


def simulate(game: str, count: int = 400, seed: int = 7):
    """Draws and winners per rank following the model exactly, plus shared amounts."""
    rng = np.random.default_rng(seed)
    truth = true_popularity(game)
    n_main, n_bonus, bonus_drawn = SHAPES[game]
    main_sensitivity, bonus_sensitivity = _rank_sensitivities(game)
    days = expected_draw_dates(game, date(2022, 1, 1), date(2026, 12, 15))[-count:]
    draws, prizes = [], []
    for day in days:
        numbers = sorted(int(n) for n in rng.choice(n_main, 5, replace=False) + 1)
        extra = sorted(int(b) for b in rng.choice(n_bonus, bonus_drawn, replace=False) + 1)
        row = {"date": day.isoformat(), **{f"n{i + 1}": n for i, n in enumerate(numbers)}}
        row.update({"s1": extra[0], "s2": extra[1]} if game == EUROMILLIONS else {"lucky": extra[0]})
        draws.append(row)
        main_log = (np.log(truth.main[[n - 1 for n in numbers]]).sum()
                    + consecutive_pairs(numbers) * np.log(truth.consecutive)
                    + is_birthday_grid(numbers) * np.log(truth.birthday))
        bonus_log = np.log(truth.bonus[[b - 1 for b in extra]]).sum()
        grids_played = rng.uniform(2e7, 6e7)  # unknown to the estimate
        for rank in range(1, PRIZE_TABLES[game].rank_count + 1):
            odds = 10.0 ** (-(PRIZE_TABLES[game].rank_count - rank) / 2 - 1.5)
            winners = grids_played * odds * np.exp(
                main_sensitivity[rank] * main_log + bonus_sensitivity[rank] * bonus_log
                + rng.normal(0, NOISE))
            prizes.append({"draw_date": day.isoformat(), "rank": rank, "winners": winners,
                           "amount": 0.05 * grids_played / winners})  # a fixed share of the stakes
    return pd.DataFrame(draws).iloc[::-1], pd.DataFrame(prizes), truth


@pytest.mark.unit
class TestPatterns:
    def test_consecutive_pairs(self):
        assert consecutive_pairs([3, 17, 28, 40, 49]) == 0
        assert consecutive_pairs([3, 4, 28, 40, 41]) == 2
        assert consecutive_pairs([10, 12, 11, 40, 49]) == 2  # 10-11-12, any order

    def test_birthday_grid(self):
        assert is_birthday_grid([1, 7, 12, 25, 31]) is True
        assert is_birthday_grid([1, 7, 12, 25, 32]) is False

    def test_rank_sensitivities(self):
        main, bonus = _rank_sensitivities(EUROMILLIONS)
        assert main[13] == pytest.approx(2 / 5 - 3 / 45) and bonus[13] == pytest.approx(-2 / 10)  # 2 + 0
        assert main[1] == pytest.approx(1.0) and bonus[1] == pytest.approx(1.0)                   # 5 + 2
        main, bonus = _rank_sensitivities(FRENCH_LOTO)
        assert bonus[9] == pytest.approx(1.0)       # lucky number matched
        assert main[9] == pytest.approx(-0.028, abs=1e-3)  # none or one number: almost insensitive
        assert bonus[8] == pytest.approx(-1 / 9)    # 2 + 0


@pytest.mark.statistics
class TestEstimate:
    @pytest.mark.parametrize("game", [EUROMILLIONS, FRENCH_LOTO])
    def test_estimate_recovers_the_popularity_behind_the_winners(self, game):
        draws, prizes, truth = simulate(game)

        estimate = estimate_popularity(game, draws, prizes)

        assert estimate.draws == 400
        assert (estimate.first_draw, estimate.last_draw) == (
            date.fromisoformat(draws["date"].min()), date.fromisoformat(draws["date"].max()))
        np.testing.assert_allclose(estimate.main, truth.main, rtol=0.12)
        np.testing.assert_allclose(estimate.bonus, truth.bonus, rtol=0.05)
        assert np.corrcoef(np.log(estimate.main), np.log(truth.main))[0, 1] > 0.97
        assert estimate.consecutive == pytest.approx(truth.consecutive, rel=0.08)
        assert estimate.birthday == pytest.approx(truth.birthday, rel=0.12)
        assert np.exp(np.log(estimate.main).mean()) == pytest.approx(1.0)  # 1.0 is an average number

    def test_estimate_does_not_depend_on_how_many_grids_were_played(self):
        draws, prizes, _ = simulate(EUROMILLIONS)
        busy = prizes.copy()
        tripled = busy["draw_date"] > "2026-01-01"  # e.g. a period of big jackpots
        busy.loc[tripled, "winners"] *= 3
        first = estimate_popularity(EUROMILLIONS, draws, prizes)
        second = estimate_popularity(EUROMILLIONS, draws, busy)
        np.testing.assert_allclose(first.main, second.main)

    def test_draws_without_winners_or_before_the_prize_table_are_ignored(self):
        draws, prizes, _ = simulate(FRENCH_LOTO)
        last_day = prizes["draw_date"].max()
        prizes.loc[(prizes["draw_date"] == last_day) & (prizes["rank"] == 9), "winners"] = 0
        first_day = prizes["draw_date"].min()
        prizes.loc[(prizes["draw_date"] == first_day) & (prizes["rank"] == 5), "winners"] = np.nan
        old = pd.DataFrame([{"date": "2010-01-02", "n1": 1, "n2": 2, "n3": 3, "n4": 4, "n5": 5, "lucky": 1}])
        old_prizes = pd.DataFrame([{"draw_date": "2010-01-02", "rank": rank, "winners": 10.0, "amount": 1.0}
                                   for rank in FIT_RANKS[FRENCH_LOTO]])
        duplicate = draws.iloc[[5]]  # the same draw stored twice
        estimate = estimate_popularity(
            FRENCH_LOTO, pd.concat([draws, old, duplicate]), pd.concat([prizes, old_prizes]))
        assert estimate.draws == 398 and estimate.first_draw > date(2017, 3, 6)

    def test_prizes_without_columns_is_an_error_not_a_crash(self):
        draws, _, _ = simulate(EUROMILLIONS, count=5)
        with pytest.raises(ValueError, match="not enough draws"):
            estimate_popularity(EUROMILLIONS, draws, pd.DataFrame())

    def test_estimate_recovers_what_simulated_players_pick(self):
        """The model is a first-order approximation: check it against actual players."""
        rng = np.random.default_rng(11)
        players, n_draws = 200_000, 300
        main_taste, star_taste = rng.normal(0, 0.25, 50), rng.normal(0, 0.25, 12)
        # Gumbel top-k: each player picks numbers without replacement, in proportion to the tastes
        picked = np.argpartition(-(main_taste + rng.gumbel(size=(players, 50))), 5, axis=1)[:, :5]
        stars = np.argpartition(-(star_taste + rng.gumbel(size=(players, 12))), 2, axis=1)[:, :2]
        grids = np.zeros((players, 50), dtype=np.float32)
        grid_stars = np.zeros((players, 12), dtype=np.float32)
        np.put_along_axis(grids, picked, 1, axis=1)
        np.put_along_axis(grid_stars, stars, 1, axis=1)

        days = expected_draw_dates(EUROMILLIONS, date(2022, 1, 1), date(2026, 12, 15))[-n_draws:]
        draws, prizes = [], []
        for day in days:
            numbers = rng.choice(50, 5, replace=False)
            extra = rng.choice(12, 2, replace=False)
            draws.append({"date": day.isoformat(), **{f"n{i + 1}": int(n) + 1 for i, n in enumerate(numbers)},
                          "s1": int(extra[0]) + 1, "s2": int(extra[1]) + 1})
            playing = int(rng.uniform(0.6, 1.0) * players)  # not everybody plays every draw
            hits = grids[:playing][:, numbers].sum(axis=1).astype(int)
            star_hits = grid_stars[:playing][:, extra].sum(axis=1).astype(int)
            counts = np.bincount(hits * 3 + star_hits, minlength=18)
            for (main_matches, bonus_matches), rank in PRIZE_TABLES[EUROMILLIONS].ranks.items():
                prizes.append({"draw_date": day.isoformat(), "rank": rank, "amount": 1.0,
                               "winners": int(counts[main_matches * 3 + bonus_matches])})

        estimate = estimate_popularity(EUROMILLIONS, pd.DataFrame(draws), pd.DataFrame(prizes))

        for estimated, held in ((estimate.main, grids.mean(axis=0)), (estimate.bonus, grid_stars.mean(axis=0))):
            truth = np.log(held) - np.log(held).mean()
            slope, _ = np.polyfit(truth, np.log(estimated), 1)
            assert np.corrcoef(truth, np.log(estimated))[0, 1] > 0.97
            assert 0.9 < slope < 1.25

    def test_too_few_draws_is_an_error(self):
        draws, prizes, _ = simulate(EUROMILLIONS, count=50)
        with pytest.raises(ValueError, match="not enough draws"):
            estimate_popularity(EUROMILLIONS, draws, prizes)
        with pytest.raises(ValueError, match="not enough draws"):
            estimate_popularity(EUROMILLIONS, draws, prizes.iloc[:0])

    @pytest.mark.parametrize("game", [EUROMILLIONS, FRENCH_LOTO])
    def test_unpopular_draws_paid_more_on_held_out_draws(self, game):
        draws, prizes, _ = simulate(game)
        check = verify_payouts(game, draws, prizes)
        assert len(check) > 3 and (check["draws"] == 120).all()
        assert (check["ratio"] > 1.05).all()
        assert check.loc[check["rank"] == 4, "matches"].item() == ("4 + 2" if game == EUROMILLIONS else "4 + 0")

    def test_ranks_with_a_fixed_amount_are_left_out_of_the_check(self):
        draws, prizes, _ = simulate(FRENCH_LOTO)
        prizes.loc[prizes["rank"] == 8, "amount"] = 5.0  # as before the shared amounts of 2019
        check = verify_payouts(FRENCH_LOTO, draws, prizes)
        assert 8 not in set(check["rank"]) and set(check["rank"]) == set(PAYOUT_RANKS[FRENCH_LOTO]) - {8}


@pytest.mark.unit
class TestUnpopularGrids:
    def test_index_multiplies_numbers_bonus_and_patterns(self):
        popularity = true_popularity(FRENCH_LOTO)
        plain = popularity.index([35, 40, 44, 46, 48], [10])
        assert plain == pytest.approx(np.prod(popularity.main[[34, 39, 43, 45, 47]]) * popularity.bonus[9])
        with_pair = popularity.index([35, 36, 44, 46, 48], [10])
        assert with_pair == pytest.approx(plain * 0.85)  # 36 is as popular as 40
        birthday = popularity.index([1, 5, 12, 20, 30], [1])
        assert birthday == pytest.approx(np.prod(popularity.main[[0, 4, 11, 19, 29]]) * popularity.bonus[0] * 1.3)
        assert birthday > 3 * plain

    def test_least_popular_keeps_distinct_grids_least_shared_first(self):
        popularity = true_popularity(EUROMILLIONS)
        high, low, mixed = ((40, 42, 44, 46, 48), (11, 12)), ((1, 3, 5, 7, 9), (1, 2)), ((1, 3, 44, 46, 48), (5, 6))
        kept = least_popular([low, mixed, high, ((48, 46, 44, 42, 40), (12, 11))], popularity, 2)
        assert [grid for grid, _ in kept] == [high, mixed]
        assert kept[0][1] < kept[1][1] < popularity.index(*low)

    def test_generator_asks_the_strategy_for_a_pool_of_candidates(self):
        popularity = true_popularity(FRENCH_LOTO)
        asked = []

        def strategy(training, count):
            asked.append(count)
            return [((n, n + 2, n + 4, n + 6, n + 8), (1,)) for n in range(1, count + 1)]

        grids = unpopular_generator(strategy, popularity, pool=10)(pd.DataFrame(), 3)
        assert asked == [30] and len(grids) == 3
        assert all(min(numbers) >= 24 for numbers, _ in grids)  # the high, less played ones

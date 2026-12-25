"""
Tests for the strategy registry and the strategy lab (combination, overlap, saved strategies).
"""

import random

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core import strategy_registry as registry
from src.core.database import Base, CustomStrategy
from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, check_numbers
from src.core.strategy_lab import (
    CONSENSUS,
    Combination,
    chance_overlap,
    combined_generator,
    combined_scores,
    delete_combination,
    list_combinations,
    missing_components,
    overlap_matrix,
    pick_shares,
    save_combination,
    sync_saved_strategies,
)
from src.utils.backtesting import RANDOM_BASELINE, evaluate_strategies, random_generator, walk_forward


def make_draws(game: str, count: int, seed: int = 1) -> pd.DataFrame:
    """Uniform random draws of the current formula, most recent first."""
    rng = random.Random(seed)
    rows = []
    for day in pd.date_range(end="2026-12-15", periods=count, freq="3D"):
        numbers = rng.sample(range(1, 51 if game == EUROMILLIONS else 50), 5)
        row = {"date": day.strftime("%Y-%m-%d"), **{f"n{i + 1}": n for i, n in enumerate(numbers)}}
        if game == EUROMILLIONS:
            row["s1"], row["s2"] = rng.sample(range(1, 13), 2)
        else:
            row["lucky"] = rng.randint(1, 10)
        rows.append(row)
    return pd.DataFrame(rows).iloc[::-1].reset_index(drop=True)


def fixed(numbers, bonus):
    """Strategy always playing the same grid."""
    return lambda training, count: [(tuple(numbers), tuple(bonus))] * count


@pytest.fixture(autouse=True)
def clean_registry():
    """Strategies registered by a test do not leak into the others."""
    saved = {game: dict(strategies) for game, strategies in registry._registry.items()}
    yield
    for game, strategies in saved.items():
        registry._registry[game].clear()
        registry._registry[game].update(strategies)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    yield db
    db.close()


@pytest.fixture
def three_strategies():
    registry.register(EUROMILLIONS, "A", fixed([1, 2, 3, 4, 5], [1, 2]))
    registry.register(EUROMILLIONS, "B", fixed([1, 2, 3, 10, 11], [1, 3]))
    registry.register(EUROMILLIONS, "C", fixed([1, 2, 20, 21, 22], [4, 5]))


@pytest.mark.unit
class TestRegistry:
    @pytest.mark.parametrize("game", [EUROMILLIONS, FRENCH_LOTO])
    def test_built_in_strategies_are_registered_for_both_games(self, game):
        strategies = registry.all_strategies(game)
        assert [s.name for s in strategies] == [name for name, _ in registry.BUILT_IN_METHODS]
        assert {s.kind for s in strategies} == {registry.BUILT_IN}

    def test_register_get_and_unregister(self):
        added = registry.register(FRENCH_LOTO, "  Mine ", fixed([1, 2, 3, 4, 5], [1]))
        assert added.name == "Mine" and registry.get(FRENCH_LOTO, "Mine") is added
        assert registry.all_strategies(FRENCH_LOTO)[-1] is added
        with pytest.raises(KeyError, match="unknown strategy"):
            registry.get(EUROMILLIONS, "Mine")
        registry.unregister(FRENCH_LOTO, "Mine")
        assert "Mine" not in [s.name for s in registry.all_strategies(FRENCH_LOTO)]

    def test_names_are_unique_per_game(self):
        with pytest.raises(ValueError, match="already exists"):
            registry.register(EUROMILLIONS, "Frequency Analysis", fixed([1, 2, 3, 4, 5], [1, 2]))
        with pytest.raises(ValueError, match="needs a name"):
            registry.register(EUROMILLIONS, "  ", fixed([1, 2, 3, 4, 5], [1, 2]))

    def test_decorator_declares_a_strategy_for_both_games(self):
        @registry.strategy("Lowest numbers")
        def lowest(training, count, rules):
            return [(range(1, rules.main_count + 1), range(1, rules.bonus_count + 1))] * count

        euro = registry.get(EUROMILLIONS, "Lowest numbers").generate(make_draws(EUROMILLIONS, 5), 2)
        loto = registry.get(FRENCH_LOTO, "Lowest numbers").generate(make_draws(FRENCH_LOTO, 5), 2)
        assert euro == [((1, 2, 3, 4, 5), (1, 2))] * 2
        assert loto == [((1, 2, 3, 4, 5), (1,))] * 2

    def test_backtest_accepts_registry_strategies_and_generators(self):
        data = make_draws(EUROMILLIONS, 160)
        mine = registry.register(EUROMILLIONS, "Mine", fixed([1, 2, 3, 4, 5], [1, 2]))
        results = evaluate_strategies(
            data, EUROMILLIONS, test_draws=30, grids_per_draw=2,
            strategies=[mine, ("Other", fixed([6, 7, 8, 9, 10], [3, 4]))])
        assert set(results["strategy"]) == {"Mine", "Other", RANDOM_BASELINE}
        assert results["error"].isna().all()

    def test_backtest_defaults_to_the_whole_registry(self, monkeypatch):
        monkeypatch.setitem(registry._registry, FRENCH_LOTO, {})
        registry.register(FRENCH_LOTO, "Only one", fixed([1, 2, 3, 4, 5], [1]))
        results = evaluate_strategies(make_draws(FRENCH_LOTO, 140), FRENCH_LOTO, test_draws=20)
        assert set(results["strategy"]) == {"Only one", RANDOM_BASELINE}


@pytest.mark.unit
class TestCombination:
    def test_pick_shares(self):
        rules = registry.next_draw_rules(EUROMILLIONS, make_draws(EUROMILLIONS, 3))
        main, bonus = pick_shares([((1, 2, 3, 4, 5), (1, 2)), ((1, 2, 3, 10, 11), (1, 3))], rules)
        assert len(main) == 50 and len(bonus) == 12
        assert main[0] == 1.0 and main[3] == 0.5 and main[9] == 0.5 and main[49] == 0.0
        assert bonus[0] == 1.0 and bonus[1] == 0.5 and bonus[3] == 0.0

    @pytest.mark.parametrize("kwargs, message", [
        (dict(components=(("A", 1.0),)), "at least two"),
        (dict(components=(("A", 1.0), ("A", 2.0))), "only appear once"),
        (dict(components=(("A", 1.0), ("B", 0.0))), "weights must be positive"),
        (dict(components=(("A", 1.0), ("B", 1.0)), method="magic"), "unknown method"),
        (dict(components=(("A", 1.0), ("B", 1.0)), min_votes=3), "min_votes"),
        (dict(components=(("A", 1.0), ("B", 1.0)), focus=0), "must be positive"),
    ])
    def test_invalid_recipes_are_rejected(self, kwargs, message):
        with pytest.raises(ValueError, match=message):
            Combination(**kwargs)

    def test_json_round_trip(self):
        recipe = Combination((("A", 2.0), ("B", 1.0)), method=CONSENSUS, min_votes=1, focus=3.5)
        assert Combination.from_json(recipe.to_json()) == recipe

    def test_weighted_scores_follow_the_weights(self, three_strategies):
        data = make_draws(EUROMILLIONS, 5)
        main, bonus = combined_scores(EUROMILLIONS, data, Combination((("A", 3.0), ("B", 1.0))))
        assert main[0] == pytest.approx(1.0)    # 1: picked by both
        assert main[3] == pytest.approx(0.75)   # 4: only A, weight 3 out of 4
        assert main[9] == pytest.approx(0.25)   # 10: only B
        assert main[19] == 0.0
        assert bonus[0] == pytest.approx(1.0) and bonus[2] == pytest.approx(0.25)

    def test_consensus_keeps_the_numbers_enough_strategies_favour(self, three_strategies):
        data = make_draws(EUROMILLIONS, 5)
        recipe = Combination((("A", 1.0), ("B", 1.0), ("C", 1.0)), method=CONSENSUS, min_votes=1)
        main, _ = combined_scores(EUROMILLIONS, data, recipe)
        assert main[0] == 3 and main[2] == 2 and main[3] == 1 and main[29] == 0

    def test_consensus_lowers_the_bar_when_too_few_numbers_qualify(self, three_strategies):
        data = make_draws(EUROMILLIONS, 5)
        recipe = Combination((("A", 1.0), ("B", 1.0), ("C", 1.0)), method=CONSENSUS, min_votes=3)
        main, bonus = combined_scores(EUROMILLIONS, data, recipe)
        # Only 1 and 2 get three votes, and 3 gets two: the bar drops to one vote to fill five numbers.
        assert np.count_nonzero(main) == 10 and main[0] == 3
        assert np.count_nonzero(bonus) == 5

    @pytest.mark.parametrize("game", [EUROMILLIONS, FRENCH_LOTO])
    @pytest.mark.parametrize("method", ["weighted", "consensus"])
    def test_combined_grids_follow_the_rules(self, game, method):
        data = make_draws(game, 150)
        recipe = Combination((("Frequency Analysis", 1.0), ("Mixed Strategy", 2.0)),
                             method=method, min_votes=1)
        np.random.seed(5)
        grids = combined_generator(game, recipe)(data, 8)
        assert len(grids) == 8 and len(set(grids)) == 8
        day = pd.Timestamp(data["date"].max()).date()
        assert [check_numbers(game, day, numbers, bonus) for numbers, bonus in grids] == [None] * 8

    def test_high_focus_concentrates_on_the_best_rated_numbers(self, three_strategies):
        data = make_draws(EUROMILLIONS, 5)
        np.random.seed(2)
        grids = combined_generator(EUROMILLIONS, Combination((("A", 1.0), ("B", 1.0)), focus=5.0))(data, 6)
        for numbers, _ in grids:
            assert {1, 2, 3} <= set(numbers)  # rated 1.0 against 0.5 for the others
            assert set(numbers) <= {1, 2, 3, 4, 5, 10, 11}

    def test_generator_returns_fewer_grids_rather_than_duplicates(self, three_strategies):
        registry.register(EUROMILLIONS, "A again", fixed([1, 2, 3, 4, 5], [1, 2]))
        recipe = Combination((("A", 1.0), ("A again", 1.0)))
        assert combined_generator(EUROMILLIONS, recipe)(make_draws(EUROMILLIONS, 5), 4) == [
            ((1, 2, 3, 4, 5), (1, 2))]

    def test_component_returning_nothing_is_an_error(self, three_strategies):
        registry.register(EUROMILLIONS, "Empty", lambda training, count: [])
        with pytest.raises(ValueError, match="'Empty' returned no grid"):
            combined_scores(EUROMILLIONS, make_draws(EUROMILLIONS, 5), Combination((("A", 1.0), ("Empty", 1.0))))

    def test_backtested_combination_never_sees_the_draws_it_is_scored_on(self, three_strategies):
        data = make_draws(EUROMILLIONS, 160)
        seen = []

        def spy(training, count):
            seen.append(pd.Timestamp(training["date"].max()))
            return [((1, 2, 3, 4, 5), (1, 2))] * count

        registry.register(EUROMILLIONS, "Spy", spy)
        generate = combined_generator(EUROMILLIONS, Combination((("Spy", 1.0), ("B", 1.0))))
        walk_forward(data, EUROMILLIONS, generate, test_draws=40, grids_per_draw=2, refit_every=10)

        dates = sorted(pd.to_datetime(data["date"]))
        block_starts = [dates[len(dates) - 40 + 10 * block] for block in range(4)]
        assert len(seen) == 4
        assert all(last_seen < first_scored for last_seen, first_scored in zip(seen, block_starts))

    def test_unknown_component_is_an_error(self):
        recipe = Combination((("Frequency Analysis", 1.0), ("Gone", 1.0)))
        with pytest.raises(KeyError, match="Gone"):
            combined_generator(EUROMILLIONS, recipe)(make_draws(EUROMILLIONS, 120), 1)


@pytest.mark.unit
class TestOverlap:
    def test_overlap_counts_shared_numbers(self, three_strategies):
        data = make_draws(EUROMILLIONS, 5)
        registry.register(EUROMILLIONS, "Random", random_generator(EUROMILLIONS, random.Random(4)))
        registry.register(EUROMILLIONS, "Broken", lambda training, count: 1 / 0)

        overlap = overlap_matrix(EUROMILLIONS, data, ["A", "B", "C", "Random", "Broken"], sample_size=200)

        assert overlap.loc["A", "A"] == 5 and overlap.loc["A", "B"] == 3 and overlap.loc["B", "C"] == 2
        assert overlap.loc["B", "A"] == overlap.loc["A", "B"]
        assert overlap.loc["Random", "Random"] == pytest.approx(chance_overlap(EUROMILLIONS, data), abs=0.05)
        assert overlap.loc["Random", "A"] == pytest.approx(0.5, abs=0.15)
        assert overlap.loc["Broken"].isna().all() and overlap["Broken"].isna().all()

    def test_overlap_of_a_strategy_does_not_depend_on_the_others(self):
        data = make_draws(EUROMILLIONS, 5)
        registry.register(EUROMILLIONS, "R1", random_generator(EUROMILLIONS, random))
        registry.register(EUROMILLIONS, "R2", random_generator(EUROMILLIONS, random))
        random.seed(99)
        before = random.getstate()

        alone = overlap_matrix(EUROMILLIONS, data, ["R2"], sample_size=20)
        together = overlap_matrix(EUROMILLIONS, data, ["R1", "R2"], sample_size=20)

        assert together.loc["R2", "R2"] == alone.loc["R2", "R2"]
        assert together.loc["R1", "R1"] != together.loc["R2", "R2"]  # same code, different streams
        assert random.getstate() == before  # the global generators are left as found

    def test_strategy_returning_nothing_is_left_blank(self, three_strategies):
        registry.register(EUROMILLIONS, "Empty", lambda training, count: [])
        overlap = overlap_matrix(EUROMILLIONS, make_draws(EUROMILLIONS, 5), ["A", "Empty"], sample_size=3)
        assert overlap.loc["A", "A"] == 5 and overlap.loc["Empty"].isna().all()

    def test_overlap_defaults_to_every_strategy(self):
        overlap = overlap_matrix(FRENCH_LOTO, make_draws(FRENCH_LOTO, 150), sample_size=5)
        assert list(overlap.index) == [name for name, _ in registry.BUILT_IN_METHODS]
        assert overlap.notna().all().all()
        assert chance_overlap(FRENCH_LOTO, make_draws(FRENCH_LOTO, 5)) == pytest.approx(25 / 49)


@pytest.mark.database
class TestSavedStrategies:
    RECIPE = Combination((("Frequency Analysis", 2.0), ("Mixed Strategy", 1.0)))

    def test_saved_strategy_joins_the_registry(self, session):
        save_combination(session, FRENCH_LOTO, " My blend ", self.RECIPE)

        assert list_combinations(session, FRENCH_LOTO) == [("My blend", self.RECIPE)]
        assert list_combinations(session, EUROMILLIONS) == []
        saved = registry.get(FRENCH_LOTO, "My blend")
        assert saved.kind == registry.COMBINED
        assert len(saved.generate(make_draws(FRENCH_LOTO, 150), 3)) == 3

    @pytest.mark.parametrize("name, message", [
        ("", "needs a name"), ("Frequency Analysis", "already exists"), ("My blend", "already exists")])
    def test_bad_names_are_refused(self, session, name, message):
        save_combination(session, FRENCH_LOTO, "My blend", self.RECIPE)
        with pytest.raises(ValueError, match=message):
            save_combination(session, FRENCH_LOTO, name, self.RECIPE)
        assert len(list_combinations(session, FRENCH_LOTO)) == 1

    def test_a_combination_cannot_be_combined_again(self, session):
        save_combination(session, FRENCH_LOTO, "My blend", self.RECIPE)
        nested = Combination((("My blend", 1.0), ("Mixed Strategy", 1.0)))
        with pytest.raises(ValueError, match="cannot be combined again"):
            save_combination(session, FRENCH_LOTO, "Nested", nested)
        with pytest.raises(ValueError, match="cannot be combined again"):
            combined_generator(FRENCH_LOTO, nested)(make_draws(FRENCH_LOTO, 150), 1)

    def test_delete(self, session):
        save_combination(session, FRENCH_LOTO, "My blend", self.RECIPE)
        assert delete_combination(session, FRENCH_LOTO, "My blend") is True
        assert delete_combination(session, FRENCH_LOTO, "My blend") is False
        assert list_combinations(session, FRENCH_LOTO) == []
        with pytest.raises(KeyError):
            registry.get(FRENCH_LOTO, "My blend")

    def test_sync_makes_the_registry_match_the_database(self, session):
        save_combination(session, EUROMILLIONS, "Kept", self.RECIPE)
        save_combination(session, EUROMILLIONS, "Dropped", self.RECIPE)
        session.query(CustomStrategy).filter(CustomStrategy.name == "Dropped").delete()
        session.add(CustomStrategy(game=EUROMILLIONS, name="Unreadable", definition="{not json"))
        session.commit()
        registry.unregister(EUROMILLIONS, "Kept")  # as after a restart

        sync_saved_strategies(session)
        sync_saved_strategies(session)  # nothing changed: a no-op

        combined = [s.name for s in registry.all_strategies(EUROMILLIONS) if s.kind == registry.COMBINED]
        assert combined == ["Kept"]
        assert [s.name for s in registry.all_strategies(EUROMILLIONS)][:10] == [
            name for name, _ in registry.BUILT_IN_METHODS]

    def test_unreadable_row_is_listed_keeps_its_name_and_can_be_removed(self, session):
        session.add(CustomStrategy(game=FRENCH_LOTO, name="Broken", definition="{not json"))
        session.commit()

        assert list_combinations(session, FRENCH_LOTO) == [("Broken", None)]
        with pytest.raises(ValueError, match="already exists"):
            save_combination(session, FRENCH_LOTO, "Broken", self.RECIPE)
        assert delete_combination(session, FRENCH_LOTO, "Broken") is True
        save_combination(session, FRENCH_LOTO, "Broken", self.RECIPE)  # the session is still usable
        assert list_combinations(session, FRENCH_LOTO) == [("Broken", self.RECIPE)]

    def test_missing_components_are_reported(self):
        recipe = Combination((("Frequency Analysis", 1.0), ("Gone", 1.0)))
        assert missing_components(FRENCH_LOTO, recipe) == ["Gone"]
        assert missing_components(FRENCH_LOTO, self.RECIPE) == []

    def test_replace_kind_refuses_a_name_already_used(self):
        with pytest.raises(ValueError, match="already exists"):
            registry.replace_kind(EUROMILLIONS, registry.COMBINED,
                                  {"Frequency Analysis": fixed([1, 2, 3, 4, 5], [1, 2])})

"""
Walk-forward backtest of the prediction strategies against chance.

For every test draw, a strategy only sees the draws that came before it,
generates grids, and the grids are scored against that draw. Results are
compared with what pure chance gives: the exact expectation from the game
rules, a random-pick baseline run through the same pipeline, and a
significance test corrected for the number of strategies compared.

A draw is independent of anything chosen before it, so under the "no skill"
hypothesis the expected number of matches is known exactly whatever the
strategy does. That is what makes the comparison fair.
"""

import argparse
import logging
import random
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, RulePeriod, rules_for

logger = logging.getLogger(__name__)

RANDOM_BASELINE = "Random baseline"
MIN_TRAINING_DRAWS = 100
SIGNIFICANCE = 0.05

NO_DIFFERENCE = "no different from chance"
BETTER = "better than chance"
WORSE = "worse than chance"

# Display name -> method of the strategy class (same names for both games)
STRATEGY_METHODS = [
    ("Frequency Analysis", "frequency_strategy"),
    ("Risk/Reward Balance", "risk_reward_strategy"),
    ("Markov Chain Model", "markov_strategy"),
    ("Time Series Analysis", "time_series_strategy"),
    ("Bayesian Inference", "bayesian_strategy"),
    ("Coverage Optimization", "coverage_optimization_strategy"),
    ("Temporal Patterns", "temporal_pattern_strategy"),
    ("Stratified Sampling", "stratified_sampling_strategy"),
    ("Anti-Cognitive Bias", "cognitive_bias_strategy"),
    ("Mixed Strategy", "mixed_strategy"),
]

_BONUS_COLUMNS = {EUROMILLIONS: ["s1", "s2"], FRENCH_LOTO: ["lucky"]}
_TABLES = {EUROMILLIONS: "euromillions_drawings", FRENCH_LOTO: "french_loto_drawings"}

Grid = Tuple[Tuple[int, ...], Tuple[int, ...]]  # (numbers, bonus numbers)
Generator = Callable[[pd.DataFrame, int], List[Grid]]


@dataclass(frozen=True)
class Chance:
    """What a random grid scores on average under given rules."""

    main: float   # expected main-number matches
    bonus: float  # expected star / lucky-number matches
    win: float    # probability of winning any prize

    @property
    def total(self) -> float:
        return self.main + self.bonus


def is_winning(game: str, main_matches: int, bonus_matches: int) -> bool:
    """Whether a grid wins a prize, lowest rank included (current prize tables)."""
    if game == EUROMILLIONS:
        return main_matches >= 2 or (main_matches == 1 and bonus_matches == 2)
    # French Loto: two numbers, or the lucky number alone (stake refunded)
    return main_matches >= 2 or bonus_matches >= 1


@lru_cache(maxsize=None)
def _chance(game: str, rules: RulePeriod) -> Chance:
    main = scipy_stats.hypergeom(rules.main_max, rules.main_count, rules.main_count)
    bonus = scipy_stats.hypergeom(rules.bonus_max, rules.bonus_count, rules.bonus_count)
    win = sum(
        main.pmf(i) * bonus.pmf(j)
        for i in range(rules.main_count + 1)
        for j in range(rules.bonus_count + 1)
        if is_winning(game, i, j)
    )
    return Chance(main=float(main.mean()), bonus=float(bonus.mean()), win=float(win))


def chance_expectation(game: str, day: date) -> Chance:
    """Expected score of a random grid for the rules in force on a draw date."""
    rules = rules_for(game, day)
    if rules is None or not rules.current_formula:
        raise ValueError(f"no current-formula rules for {game} on {day}")
    return _chance(game, rules)


def _to_grid(combination: dict) -> Grid:
    """Normalize the two result formats returned by the strategy classes."""
    numbers = combination.get("numbers")
    if numbers is None:
        numbers = combination["main_numbers"]
    bonus = combination.get("stars")
    if bonus is None:
        lucky = combination.get("lucky_number", combination.get("lucky"))
        bonus = [lucky]
    return tuple(int(n) for n in numbers), tuple(int(b) for b in bonus)


def strategy_generator(game: str, method: str) -> Generator:
    """Grid generator running one strategy method on the training draws."""

    def generate(training: pd.DataFrame, count: int) -> List[Grid]:
        if game == EUROMILLIONS:
            from src.core.statistics import EuromillionsStatistics
            from src.core.strategies import PredictionStrategies
            engine = PredictionStrategies(EuromillionsStatistics(training))
        else:
            from src.core.french_loto_statistics import FrenchLotoStatistics
            from src.core.french_loto_strategy import FrenchLotoStrategy
            engine = FrenchLotoStrategy(FrenchLotoStatistics(training))
        return [_to_grid(c) for c in getattr(engine, method)(num_combinations=count)]

    return generate


def random_generator(game: str, rng: random.Random) -> Generator:
    """Uniform random grids for the rules following the training draws."""

    def generate(training: pd.DataFrame, count: int) -> List[Grid]:
        rules = rules_for(game, pd.Timestamp(training["date"].max()).date())
        return [
            (tuple(rng.sample(range(1, rules.main_max + 1), rules.main_count)),
             tuple(rng.sample(range(1, rules.bonus_max + 1), rules.bonus_count)))
            for _ in range(count)
        ]

    return generate


@dataclass
class WalkForwardResult:
    """Per-draw outcome of a walk-forward run (one entry per test draw)."""

    main: np.ndarray           # mean main matches of the grids played on the draw
    bonus: np.ndarray          # mean bonus matches
    wins: np.ndarray           # share of winning grids
    bonus_hits: np.ndarray     # share of grids with at least one bonus match
    expected: List[Chance]     # chance expectation for each draw
    max_score: int
    grids: int                 # total grids scored


def walk_forward(
    data: pd.DataFrame,
    game: str,
    generate: Generator,
    test_draws: int = 150,
    grids_per_draw: int = 5,
    refit_every: int = 5,
) -> WalkForwardResult:
    """Score a grid generator on the last `test_draws` draws without look-ahead.

    Grids are regenerated every `refit_every` draws from the draws strictly
    before that block, so no test draw is ever seen by the generator.
    """
    ordered = data.copy()
    ordered["date"] = pd.to_datetime(ordered["date"])
    ordered = ordered.sort_values("date").reset_index(drop=True)
    first_test = len(ordered) - test_draws
    if first_test < MIN_TRAINING_DRAWS:
        raise ValueError(
            f"not enough draws: {len(ordered)} for {test_draws} test draws "
            f"and {MIN_TRAINING_DRAWS} training draws"
        )

    bonus_columns = _BONUS_COLUMNS[game]
    main, bonus, wins, bonus_hits, expected = [], [], [], [], []
    max_score = 0
    grids_scored = 0
    for block_start in range(first_test, len(ordered), refit_every):
        # Most recent first, as the statistics classes expect
        training = ordered.iloc[:block_start].iloc[::-1].reset_index(drop=True)
        grids = generate(training, grids_per_draw)
        if not grids:
            raise ValueError("strategy returned no grid")
        for _, row in ordered.iloc[block_start:block_start + refit_every].iterrows():
            drawn_main = {int(row[c]) for c in ("n1", "n2", "n3", "n4", "n5")}
            drawn_bonus = {int(row[c]) for c in bonus_columns}
            scores = [
                (len(drawn_main.intersection(numbers)), len(drawn_bonus.intersection(extra)))
                for numbers, extra in grids
            ]
            main.append(np.mean([m for m, _ in scores]))
            bonus.append(np.mean([b for _, b in scores]))
            wins.append(np.mean([is_winning(game, m, b) for m, b in scores]))
            bonus_hits.append(np.mean([b > 0 for _, b in scores]))
            expected.append(chance_expectation(game, row["date"].date()))
            max_score = max(max_score, max(m + b for m, b in scores))
            grids_scored += len(scores)

    return WalkForwardResult(
        main=np.array(main), bonus=np.array(bonus), wins=np.array(wins),
        bonus_hits=np.array(bonus_hits), expected=expected, max_score=max_score,
        grids=grids_scored,
    )


def holm_adjust(p_values: Sequence[float]) -> List[float]:
    """Holm-Bonferroni correction: p-values adjusted for multiple comparisons."""
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


def _summarize(name: str, result: WalkForwardResult) -> Dict:
    expected_main = np.array([c.main for c in result.expected])
    expected_bonus = np.array([c.bonus for c in result.expected])
    # Per-draw gap to chance. Draws are independent, so a one-sample t-test
    # on these gaps tells whether the strategy differs from chance.
    gap = (result.main + result.bonus) - (expected_main + expected_bonus)
    if np.allclose(gap, gap[0]):
        # No variance, the t-test is undefined: a constant gap is either exactly chance or not
        p_value = 1.0 if np.isclose(gap[0], 0.0) else 0.0
    else:
        p_value = float(scipy_stats.ttest_1samp(gap, 0.0).pvalue)
    return {
        "strategy": name,
        "avg_number_score": float(result.main.mean()),
        "expected_number_score": float(expected_main.mean()),
        "avg_bonus_score": float(result.bonus.mean()),
        "expected_bonus_score": float(expected_bonus.mean()),
        "bonus_match_rate": float(result.bonus_hits.mean() * 100),
        "avg_score": float((result.main + result.bonus).mean()),
        "expected_score": float((expected_main + expected_bonus).mean()),
        "edge": float(gap.mean()),
        "win_rate": float(result.wins.mean() * 100),
        "expected_win_rate": float(np.mean([c.win for c in result.expected]) * 100),
        "max_score": result.max_score,
        "std_score": float((result.main + result.bonus).std()),
        "p_value": p_value,
        "total_predictions": result.grids,
        "total_tests": len(result.main),
    }


def evaluate_strategies(
    data: pd.DataFrame,
    game: str,
    test_draws: int = 150,
    grids_per_draw: int = 5,
    refit_every: int = 5,
    seed: int = 42,
    strategies: Optional[Sequence[Tuple[str, str]]] = None,
) -> pd.DataFrame:
    """Backtest every strategy and the random baseline, best average first.

    `p_adjusted` is the Holm-corrected p-value across the strategies: with
    ten strategies, one looks "significant" by luck alone about 40% of the
    time if the raw p-values are read one by one.
    """
    # The strategy classes draw from the global generators.
    random.seed(seed)
    np.random.seed(seed)

    runs = [(name, strategy_generator(game, method))
            for name, method in (strategies if strategies is not None else STRATEGY_METHODS)]
    runs.append((RANDOM_BASELINE, random_generator(game, random.Random(seed))))

    rows = []
    for name, generate in runs:
        try:
            rows.append(_summarize(
                name, walk_forward(data, game, generate, test_draws, grids_per_draw, refit_every)))
        except Exception as exc:  # one broken strategy must not hide the others
            logger.error("Backtest of %s failed: %s", name, exc)
            rows.append({"strategy": name, "error": str(exc)})

    results = pd.DataFrame(rows)
    if "error" not in results.columns:
        results["error"] = None
    if "p_value" not in results.columns:
        return results

    # The baseline is a control, not a hypothesis: keep it out of the correction.
    tested = results["p_value"].notna() & (results["strategy"] != RANDOM_BASELINE)
    results["p_adjusted"] = np.nan
    results.loc[tested, "p_adjusted"] = holm_adjust(results.loc[tested, "p_value"].tolist())

    def verdict(row) -> Optional[str]:
        if pd.isna(row["p_value"]):
            return None
        p = row["p_value"] if row["strategy"] == RANDOM_BASELINE else row["p_adjusted"]
        if p >= SIGNIFICANCE:
            return NO_DIFFERENCE
        return BETTER if row["edge"] > 0 else WORSE

    results["verdict"] = results.apply(verdict, axis=1)
    return results.sort_values("avg_score", ascending=False, na_position="last").reset_index(drop=True)


def quick_backtest(
    lottery_type: str = EUROMILLIONS,
    num_predictions: int = 5,
    test_draws: int = 150,
    refit_every: int = 10,
) -> pd.DataFrame:
    """Backtest all strategies on the draws stored in the database.

    Args:
        lottery_type: "euromillions" or "french_loto"
        num_predictions: grids played per test draw
        test_draws: number of most recent draws used as test set
        refit_every: draws between two regenerations of the grids
    """
    from src.core.database import get_db_connection

    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Could not connect to database")
    data = pd.read_sql(f"SELECT * FROM {_TABLES[lottery_type]} ORDER BY date DESC", conn)
    return evaluate_strategies(
        data, lottery_type, test_draws=test_draws,
        grids_per_draw=num_predictions, refit_every=refit_every,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Walk-forward backtest against chance")
    parser.add_argument("--game", choices=[EUROMILLIONS, FRENCH_LOTO], default=EUROMILLIONS)
    parser.add_argument("--test-draws", type=int, default=150)
    parser.add_argument("--grids", type=int, default=5, help="grids played per draw")
    parser.add_argument("--refit-every", type=int, default=5)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    results = quick_backtest(args.game, args.grids, args.test_draws, args.refit_every)
    columns = ["strategy", "avg_score", "expected_score", "edge", "win_rate",
               "expected_win_rate", "p_value", "p_adjusted", "verdict"]
    with pd.option_context("display.width", 200, "display.float_format", "{:.3f}".format):
        print(results[[c for c in columns if c in results.columns]].to_string(index=False))


if __name__ == "__main__":
    main()

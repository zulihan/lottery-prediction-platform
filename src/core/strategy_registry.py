"""
Single registry of the grid strategies of both games.

A strategy is a function that receives the draws it may learn from (most
recent first) and a number of grids, and returns that many grids. Everything
that lists or runs strategies (backtest, lab) reads this registry, so a
strategy declared once shows up everywhere.

To add a strategy, write one function and decorate it:

    @strategy("My Strategy")
    def my_strategy(training, count, rules):
        return [(numbers, bonus), ...]
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Sequence, Tuple

import pandas as pd

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, RulePeriod, rules_for

Grid = Tuple[Tuple[int, ...], Tuple[int, ...]]  # (numbers, bonus numbers)
Generator = Callable[[pd.DataFrame, int], List[Grid]]

GAMES = (EUROMILLIONS, FRENCH_LOTO)

BUILT_IN = "built-in"   # method of the historical strategy classes
CUSTOM = "custom"       # function declared with @strategy
COMBINED = "combined"   # blend of other strategies, saved from the lab

# Display name -> method of the strategy class (same names for both games)
BUILT_IN_METHODS = [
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


@dataclass(frozen=True)
class Strategy:
    name: str
    generate: Generator
    kind: str = CUSTOM


_registry: Dict[str, Dict[str, Strategy]] = {game: {} for game in GAMES}


def to_grid(combination: dict) -> Grid:
    """Normalize the two result formats returned by the strategy classes."""
    numbers = combination.get("numbers")
    if numbers is None:
        numbers = combination["main_numbers"]
    bonus = combination.get("stars")
    if bonus is None:
        lucky = combination.get("lucky_number", combination.get("lucky"))
        bonus = [lucky]
    return tuple(int(n) for n in numbers), tuple(int(b) for b in bonus)


def method_generator(game: str, method: str) -> Generator:
    """Grid generator running one method of the game's strategy class on the training draws."""

    def generate(training: pd.DataFrame, count: int) -> List[Grid]:
        if game == EUROMILLIONS:
            from src.core.statistics import EuromillionsStatistics
            from src.core.strategies import PredictionStrategies
            engine = PredictionStrategies(EuromillionsStatistics(training))
        else:
            from src.core.french_loto_statistics import FrenchLotoStatistics
            from src.core.french_loto_strategy import FrenchLotoStrategy
            engine = FrenchLotoStrategy(FrenchLotoStatistics(training))
        return [to_grid(c) for c in getattr(engine, method)(num_combinations=count)]

    return generate


def next_draw_rules(game: str, training: pd.DataFrame) -> RulePeriod:
    """Rules in force for the draw that follows the training draws."""
    return rules_for(game, pd.Timestamp(training["date"].max()).date())


def register(game: str, name: str, generate: Generator, kind: str = CUSTOM,
             replace: bool = False) -> Strategy:
    """Add a strategy to a game. Names are unique per game."""
    name = name.strip()
    if not name:
        raise ValueError("a strategy needs a name")
    if name in _registry[game] and not replace:
        raise ValueError(f"a strategy named '{name}' already exists")
    _registry[game][name] = Strategy(name=name, generate=generate, kind=kind)
    return _registry[game][name]


def unregister(game: str, name: str) -> None:
    _registry[game].pop(name, None)


def replace_kind(game: str, kind: str, strategies: Dict[str, Generator]) -> None:
    """Swap every strategy of one kind for a new set, in a single step.

    Other threads (one per browser session) never see a half-updated registry.
    """
    kept = {name: s for name, s in _registry[game].items() if s.kind != kind}
    clash = set(kept) & set(strategies)
    if clash:
        raise ValueError(f"a strategy named '{sorted(clash)[0]}' already exists")
    kept.update({name: Strategy(name=name, generate=generate, kind=kind)
                 for name, generate in strategies.items()})
    _registry[game] = kept


def strategy(name: str, games: Sequence[str] = GAMES):
    """Decorator declaring a strategy written as `function(training, count, rules) -> grids`."""

    def decorate(function):
        for game in games:
            def generate(training: pd.DataFrame, count: int, game: str = game) -> List[Grid]:
                grids = function(training, count, next_draw_rules(game, training))
                return [(tuple(int(n) for n in numbers), tuple(int(b) for b in bonus))
                        for numbers, bonus in grids]
            register(game, name, generate, kind=CUSTOM)
        return function

    return decorate


def get(game: str, name: str) -> Strategy:
    try:
        return _registry[game][name]
    except KeyError:
        raise KeyError(f"unknown strategy '{name}' for {game}") from None


def all_strategies(game: str) -> List[Strategy]:
    """Every strategy of a game, in declaration order."""
    return list(_registry[game].values())


for _game in GAMES:
    for _name, _method in BUILT_IN_METHODS:
        register(_game, _name, method_generator(_game, _method), kind=BUILT_IN)

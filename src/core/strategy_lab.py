"""
Strategy lab: combine strategies and measure how much they overlap.

The strategies return grids, not scores. What a strategy "thinks" of a number
is therefore read from a sample of its grids: the share of them containing the
number. Combining strategies means blending these shares, then drawing grids
that favour the best-rated numbers.
"""

import json
import logging
import random
import zlib
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.exc import IntegrityError

from src.core.database import CustomStrategy
from src.core.game_rules import RulePeriod
from src.core.strategy_registry import (
    COMBINED,
    GAMES,
    Generator,
    Grid,
    all_strategies,
    get,
    next_draw_rules,
    register,
    replace_kind,
    unregister,
)

logger = logging.getLogger(__name__)

WEIGHTED = "weighted"    # weighted average of the shares
CONSENSUS = "consensus"  # numbers favoured by at least `min_votes` strategies
METHODS = (WEIGHTED, CONSENSUS)
SAMPLE_SIZE = 30  # grids asked from each component to read its preferences


@dataclass(frozen=True)
class Combination:
    """Recipe of a combined strategy."""

    components: Tuple[Tuple[str, float], ...]  # (strategy name, weight)
    method: str = WEIGHTED
    min_votes: int = 2      # consensus only
    focus: float = 2.0      # 1 follows the scores, higher concentrates on the best-rated numbers
    sample_size: int = SAMPLE_SIZE

    def __post_init__(self):
        names = [name for name, _ in self.components]
        if len(names) < 2:
            raise ValueError("a combination needs at least two strategies")
        if len(set(names)) != len(names):
            raise ValueError("a strategy can only appear once in a combination")
        if self.method not in METHODS:
            raise ValueError(f"unknown method '{self.method}'")
        if any(weight <= 0 for _, weight in self.components):
            raise ValueError("weights must be positive")
        if not 1 <= self.min_votes <= len(names):
            raise ValueError(f"min_votes must be between 1 and {len(names)}")
        if self.focus <= 0 or self.sample_size < 1:
            raise ValueError("focus and sample_size must be positive")

    def to_json(self) -> str:
        return json.dumps({
            "components": [[name, weight] for name, weight in self.components],
            "method": self.method, "min_votes": self.min_votes,
            "focus": self.focus, "sample_size": self.sample_size,
        })

    @classmethod
    def from_json(cls, raw: str) -> "Combination":
        data = json.loads(raw)
        return cls(
            components=tuple((str(name), float(weight)) for name, weight in data["components"]),
            method=data["method"], min_votes=int(data["min_votes"]),
            focus=float(data["focus"]), sample_size=int(data["sample_size"]),
        )

    def describe(self) -> str:
        if self.method == CONSENSUS:
            names = ", ".join(name for name, _ in self.components)
            return f"Consensus of {names} (at least {self.min_votes} votes)"
        return "Weighted average: " + ", ".join(f"{name} x{weight:g}" for name, weight in self.components)


def pick_shares(grids: Sequence[Grid], rules: RulePeriod) -> Tuple[np.ndarray, np.ndarray]:
    """Share of the grids containing each number and each bonus number (index 0 is number 1)."""
    main = np.zeros(rules.main_max)
    bonus = np.zeros(rules.bonus_max)
    for numbers, extra in grids:
        for values, shares in ((numbers, main), (extra, bonus)):
            for value in set(values):
                if 1 <= value <= len(shares):
                    shares[value - 1] += 1
    return main / max(len(grids), 1), bonus / max(len(grids), 1)


def _consensus(shares: List[np.ndarray], chance: float, min_votes: int, needed: int) -> np.ndarray:
    """Votes per number: a strategy votes for the numbers it picks more often than chance."""
    votes = np.sum([share > chance for share in shares], axis=0).astype(float)
    # Lower the bar until enough numbers are left to fill a grid.
    for threshold in range(min_votes, 0, -1):
        if np.count_nonzero(votes >= threshold) >= needed:
            return np.where(votes >= threshold, votes, 0.0)
    return np.ones_like(votes)


def combined_scores(game: str, training: pd.DataFrame, combination: Combination
                    ) -> Tuple[np.ndarray, np.ndarray]:
    """Score of each number and each bonus number for a combination (index 0 is number 1)."""
    rules = next_draw_rules(game, training)
    main_shares, bonus_shares, weights = [], [], []
    for name, weight in combination.components:
        component = get(game, name)
        if component.kind == COMBINED:
            raise ValueError(f"'{name}' is itself a combination and cannot be combined again")
        grids = component.generate(training, combination.sample_size)
        if not grids:
            raise ValueError(f"'{name}' returned no grid")
        main, bonus = pick_shares(grids, rules)
        main_shares.append(main)
        bonus_shares.append(bonus)
        weights.append(weight)

    if combination.method == CONSENSUS:
        return (
            _consensus(main_shares, rules.main_count / rules.main_max,
                       combination.min_votes, rules.main_count),
            _consensus(bonus_shares, rules.bonus_count / rules.bonus_max,
                       combination.min_votes, rules.bonus_count),
        )
    return (np.average(main_shares, axis=0, weights=weights),
            np.average(bonus_shares, axis=0, weights=weights))


def _draw(scores: np.ndarray, count: int, focus: float) -> Tuple[int, ...]:
    """Draw `count` distinct numbers, the best-rated ones being the most likely."""
    weights = scores ** focus
    if np.count_nonzero(weights) < count:
        weights = weights + 1e-9  # not enough rated numbers: the others fill the grid
    picked = np.random.choice(len(scores), size=count, replace=False, p=weights / weights.sum())
    return tuple(sorted(int(i) + 1 for i in picked))


def combined_generator(game: str, combination: Combination) -> Generator:
    """Grid generator of a combined strategy.

    Grids are distinct. A narrow consensus or a high focus can leave fewer
    possible grids than asked: the generator then returns fewer.
    """

    def generate(training: pd.DataFrame, count: int) -> List[Grid]:
        rules = next_draw_rules(game, training)
        main, bonus = combined_scores(game, training, combination)
        grids: List[Grid] = []
        for _ in range(count * 5):  # a few extra tries to avoid repeating a grid
            grid = (_draw(main, rules.main_count, combination.focus),
                    _draw(bonus, rules.bonus_count, combination.focus))
            if grid not in grids:
                grids.append(grid)
            if len(grids) == count:
                break
        return grids

    return generate


def overlap_matrix(game: str, data: pd.DataFrame, names: Optional[Sequence[str]] = None,
                   sample_size: int = 50, seed: int = 42) -> pd.DataFrame:
    """Average count of numbers shared by a grid of one strategy and a grid of another.

    Grids are generated from the whole history. The diagonal compares a strategy
    with itself, over the pairs of different grids of its sample: how much it
    comes back to the same numbers (a strategy repeating the very same grid
    scores high too). Unrelated strategies share `main_count ** 2 / main_max`
    numbers on average.
    """
    names = list(names) if names is not None else [s.name for s in all_strategies(game)]
    rules = next_draw_rules(game, data)

    # The strategy classes draw from the global generators: give each strategy its
    # own reproducible stream, whatever ran before it, and leave the generators as found.
    python_state, numpy_state = random.getstate(), np.random.get_state()
    membership: Dict[str, np.ndarray] = {}
    try:
        for name in names:
            stream = (seed + zlib.crc32(name.encode())) % 2 ** 32
            random.seed(stream)
            np.random.seed(stream)
            try:
                grids = get(game, name).generate(data, sample_size)
                if not grids:
                    raise ValueError("no grid returned")
                matrix = np.zeros((len(grids), rules.main_max))
                for row, (numbers, _) in enumerate(grids):
                    matrix[row, [n - 1 for n in numbers if 1 <= n <= rules.main_max]] = 1
                membership[name] = matrix
            except Exception as exc:  # one broken strategy must not hide the others
                logger.error("Overlap: %s failed: %s", name, exc)
    finally:
        random.setstate(python_state)
        np.random.set_state(numpy_state)

    overlap = pd.DataFrame(np.nan, index=names, columns=names)
    for first in membership:
        for second in membership:
            shared = membership[first] @ membership[second].T
            if first == second:
                size = len(shared)
                value = (shared.sum() - np.trace(shared)) / (size * (size - 1)) if size > 1 else np.nan
            else:
                value = shared.mean()
            overlap.loc[first, second] = value
    return overlap


def chance_overlap(game: str, data: pd.DataFrame) -> float:
    """Numbers two unrelated grids share on average."""
    rules = next_draw_rules(game, data)
    return rules.main_count ** 2 / rules.main_max


def save_combination(session, game: str, name: str, combination: Combination,
                     today: Optional[date] = None) -> None:
    """Store a combined strategy and add it to the registry."""
    name = name.strip()
    if not name:
        raise ValueError("a strategy needs a name")
    for component, _ in combination.components:
        if get(game, component).kind == COMBINED:
            raise ValueError(f"'{component}' is itself a combination and cannot be combined again")
    if any(s.name == name for s in all_strategies(game)):
        raise ValueError(f"a strategy named '{name}' already exists")
    session.add(CustomStrategy(game=game, name=name, definition=combination.to_json(),
                               created_at=today or date.today()))
    try:
        session.commit()
    except IntegrityError:  # saved meanwhile elsewhere, or an unreadable row holds the name
        session.rollback()
        raise ValueError(f"a strategy named '{name}' already exists") from None
    register(game, name, combined_generator(game, combination), kind=COMBINED, replace=True)


def list_combinations(session, game: str) -> List[Tuple[str, Optional[Combination]]]:
    """Saved combined strategies of a game, oldest first. The recipe is None when unreadable."""
    rows = session.query(CustomStrategy).filter(CustomStrategy.game == game).order_by(CustomStrategy.id).all()
    combinations = []
    for row in rows:
        try:
            combinations.append((row.name, Combination.from_json(row.definition)))
        except (ValueError, KeyError, TypeError) as exc:
            logger.error("Saved strategy %s is unreadable: %s", row.name, exc)
            combinations.append((row.name, None))
    return combinations


def missing_components(game: str, combination: Combination) -> List[str]:
    """Components of a recipe that are not usable strategies of the game any more."""
    usable = {s.name for s in all_strategies(game) if s.kind != COMBINED}
    return [name for name, _ in combination.components if name not in usable]


def delete_combination(session, game: str, name: str) -> bool:
    """Delete a saved combined strategy. Returns False if it does not exist."""
    row = session.query(CustomStrategy).filter(
        CustomStrategy.game == game, CustomStrategy.name == name).first()
    if row is None:
        return False
    session.delete(row)
    session.commit()
    unregister(game, name)
    return True


_synced: Dict[str, tuple] = {}  # game -> saved recipes the registry was last built from


def sync_saved_strategies(session) -> None:
    """Make the registry hold exactly the combined strategies saved in the database.

    Cheap when nothing changed, so it can run on every page refresh.
    """
    for game in GAMES:
        saved = [(name, combination) for name, combination in list_combinations(session, game)
                 if combination is not None]
        signature = tuple((name, combination.to_json()) for name, combination in saved)
        registered = {s.name for s in all_strategies(game) if s.kind == COMBINED}
        if _synced.get(game) == signature and registered == {name for name, _ in saved}:
            continue
        try:
            replace_kind(game, COMBINED, {name: combined_generator(game, combination)
                                          for name, combination in saved})
            _synced[game] = signature
        except ValueError as exc:
            logger.error("Saved strategies of %s not loaded: %s", game, exc)

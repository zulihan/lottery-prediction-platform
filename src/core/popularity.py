"""
How popular the numbers are among players, and grids few players share.

Prizes are shared between the winners of a rank, so a grid nobody else plays
pays more when it wins. Nobody publishes what players pick, but FDJ publishes
the number of winners per rank of every draw: when popular numbers are drawn,
there are more winners than the odds alone explain.

Model: players pick each number with its own propensity. For a rank matching
k of the m drawn numbers out of n, the number of winners moves, to first
order, with `k/m - (m-k)/(n-m)` times the summed log-popularity of the drawn
numbers. Comparing the ranks of a same draw removes the unknown number of
grids played, which leaves a linear regression. Two pattern effects are added
because the data shows them in both games: consecutive numbers are avoided,
and grids made only of "birthday" numbers (up to 31) are over-played.
"""

from dataclasses import dataclass
from datetime import date
from math import comb
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, rules_for
from src.core.prizes import PRIZE_TABLES
from src.core.strategy_registry import Generator, Grid

BIRTHDAY_LIMIT = 31
MIN_DRAWS = 200

# Ranks with enough winners per draw for their count to be a reliable measure
FIT_RANKS = {EUROMILLIONS: (8, 9, 10, 11, 12, 13), FRENCH_LOTO: (5, 6, 7, 8, 9)}
# Ranks whose amount is shared between winners and that are won often enough to compare
PAYOUT_RANKS = {EUROMILLIONS: tuple(range(4, 14)), FRENCH_LOTO: tuple(range(3, 9))}

_MAIN_COLUMNS = ["n1", "n2", "n3", "n4", "n5"]
_BONUS_COLUMNS = {EUROMILLIONS: ["s1", "s2"], FRENCH_LOTO: ["lucky"]}


def consecutive_pairs(numbers: Sequence[int]) -> int:
    """Pairs of consecutive numbers in a grid (1-2-3 counts two)."""
    chosen = set(numbers)
    return sum(1 for n in chosen if n + 1 in chosen)


def is_birthday_grid(numbers: Sequence[int]) -> bool:
    """Whether every number could be a day of the month."""
    return max(numbers) <= BIRTHDAY_LIMIT


@dataclass(frozen=True)
class Popularity:
    """Relative popularity of the numbers of a game (1.0 = an average number)."""

    game: str
    main: np.ndarray      # index 0 is number 1
    bonus: np.ndarray     # stars or lucky numbers
    consecutive: float    # multiplier per pair of consecutive numbers in a grid
    birthday: float       # multiplier for a grid with every number up to 31
    draws: int            # draws the estimate is based on
    first_draw: date
    last_draw: date

    def log_index(self, numbers: Sequence[int], bonus: Sequence[int]) -> float:
        return float(
            np.log(self.main[[n - 1 for n in numbers]]).sum()
            + np.log(self.bonus[[b - 1 for b in bonus]]).sum()
            + consecutive_pairs(numbers) * np.log(self.consecutive)
            + is_birthday_grid(numbers) * np.log(self.birthday)
        )

    def index(self, numbers: Sequence[int], bonus: Sequence[int]) -> float:
        """How many players hold this exact grid, relative to an average grid."""
        return float(np.exp(self.log_index(numbers, bonus)))


def _sensitivity(matched: int, drawn: int, total: int) -> float:
    """First-order effect of the drawn numbers' log-popularity on a rank matching `matched` of them."""
    return matched / drawn - (drawn - matched) / (total - drawn)


def _rank_sensitivities(game: str) -> Tuple[Dict[int, float], Dict[int, float]]:
    """Sensitivity of each prize rank to the popularity of the drawn numbers and bonus numbers."""
    table = PRIZE_TABLES[game]
    rules = rules_for(game, table.start)
    m, n, b, total_bonus = rules.main_count, rules.main_max, rules.bonus_count, rules.bonus_max
    cases: Dict[int, List[Tuple[int, float, float]]] = {}
    for (main_matches, bonus_matches), rank in table.ranks.items():
        # A rank can cover several match counts: weight them by how often they happen
        ways = (comb(m, main_matches) * comb(n - m, m - main_matches)
                * comb(b, bonus_matches) * comb(total_bonus - b, b - bonus_matches))
        cases.setdefault(rank, []).append((
            ways, _sensitivity(main_matches, m, n), _sensitivity(bonus_matches, b, total_bonus)))
    main = {rank: sum(w * s for w, s, _ in c) / sum(w for w, _, _ in c) for rank, c in cases.items()}
    bonus = {rank: sum(w * s for w, _, s in c) / sum(w for w, _, _ in c) for rank, c in cases.items()}
    return main, bonus


@dataclass
class _Sample:
    """Draws under the current prize table, with winners and amounts per rank, oldest first."""

    days: List[date]
    main: np.ndarray        # draws x numbers, 1 where the number was drawn
    bonus: np.ndarray       # draws x bonus numbers
    patterns: np.ndarray    # draws x 2: consecutive pairs, birthday grid
    winners: pd.DataFrame   # draws x ranks
    amounts: pd.DataFrame

    def subset(self, rows: slice) -> "_Sample":
        return _Sample(self.days[rows], self.main[rows], self.bonus[rows], self.patterns[rows],
                       self.winners.iloc[rows], self.amounts.iloc[rows])


def _sample(game: str, draws: pd.DataFrame, prizes: pd.DataFrame) -> _Sample:
    table = PRIZE_TABLES[game]
    rules = rules_for(game, table.start)
    empty = _Sample([], np.zeros((0, rules.main_max)), np.zeros((0, rules.bonus_max)),
                    np.zeros((0, 2)), pd.DataFrame(), pd.DataFrame())
    if not {"draw_date", "rank", "winners", "amount"} <= set(prizes.columns):
        return empty
    draws = draws.assign(day=pd.to_datetime(draws["date"]).dt.date).drop_duplicates("day").set_index("day")
    prizes = prizes.assign(day=pd.to_datetime(prizes["draw_date"]).dt.date)
    winners = prizes.pivot_table(index="day", columns="rank", values="winners", aggfunc="first")
    amounts = prizes.pivot_table(index="day", columns="rank", values="amount", aggfunc="first")

    fit_ranks = list(FIT_RANKS[game])
    if any(rank not in winners.columns for rank in fit_ranks):
        return empty
    usable = (winners[fit_ranks] > 0).all(axis=1)
    days = sorted(day for day in winners.index[usable] if day in draws.index and day >= table.start)

    main = np.zeros((len(days), rules.main_max))
    bonus = np.zeros((len(days), rules.bonus_max))
    patterns = np.zeros((len(days), 2))
    for row, day in enumerate(days):
        numbers = [int(draws.at[day, c]) for c in _MAIN_COLUMNS]
        main[row, [n - 1 for n in numbers]] = 1
        bonus[row, [int(draws.at[day, c]) - 1 for c in _BONUS_COLUMNS[game]]] = 1
        patterns[row] = (consecutive_pairs(numbers), is_birthday_grid(numbers))
    return _Sample(days, main, bonus, patterns, winners.loc[days], amounts.loc[days])


def _fit(game: str, sample: _Sample) -> Popularity:
    if len(sample.days) < MIN_DRAWS:
        raise ValueError(
            f"not enough draws with winners per rank: {len(sample.days)}, at least {MIN_DRAWS} needed")
    ranks = list(FIT_RANKS[game])
    main_sensitivity, bonus_sensitivity = _rank_sensitivities(game)
    # Within a draw, every rank shares the same unknown number of grids played:
    # centring on the draw removes it.
    log_winners = np.log(sample.winners[ranks].to_numpy(dtype=float))
    contrasts = log_winners - log_winners.mean(axis=1, keepdims=True)
    main_c = np.array([main_sensitivity[r] for r in ranks])
    bonus_c = np.array([bonus_sensitivity[r] for r in ranks])
    main_c, bonus_c = main_c - main_c.mean(), bonus_c - bonus_c.mean()

    n_main, n_bonus = sample.main.shape[1], sample.bonus.shape[1]
    draws = len(sample.days)
    design = np.zeros((draws * len(ranks), n_main + n_bonus + 2 + len(ranks)))
    for position in range(len(ranks)):
        rows = slice(position * draws, (position + 1) * draws)
        design[rows, :n_main] = sample.main * main_c[position]
        design[rows, n_main:n_main + n_bonus] = sample.bonus * bonus_c[position]
        design[rows, n_main + n_bonus:n_main + n_bonus + 2] = sample.patterns * main_c[position]
        design[rows, n_main + n_bonus + 2 + position] = 1  # each rank has its own odds
    coefficients, *_ = np.linalg.lstsq(design, contrasts.T.reshape(-1), rcond=None)

    main_log = coefficients[:n_main]
    bonus_log = coefficients[n_main:n_main + n_bonus]
    pattern_log = coefficients[n_main + n_bonus:n_main + n_bonus + 2]
    return Popularity(
        game=game,
        main=np.exp(main_log - main_log.mean()),     # an average number is 1.0
        bonus=np.exp(bonus_log - bonus_log.mean()),
        consecutive=float(np.exp(pattern_log[0])),
        birthday=float(np.exp(pattern_log[1])),
        draws=draws, first_draw=sample.days[0], last_draw=sample.days[-1],
    )


def estimate_popularity(game: str, draws: pd.DataFrame, prizes: pd.DataFrame) -> Popularity:
    """Estimate number popularity from the winners per rank.

    Args:
        draws: one row per draw with `date`, `n1`..`n5` and the bonus columns
        prizes: rows of the `draw_prizes` table (`draw_date`, `rank`, `winners`, `amount`)
    """
    return _fit(game, _sample(game, draws, prizes))


def verify_payouts(game: str, draws: pd.DataFrame, prizes: pd.DataFrame,
                   train_share: float = 0.7) -> pd.DataFrame:
    """Check on draws the estimate has not seen that unpopular draws paid more.

    Popularity is estimated on the oldest `train_share` of the draws. The other
    draws are split in three by the predicted popularity of what was drawn, and
    the amount paid per winner is compared between the least and the most
    popular third, rank by rank.
    """
    sample = _sample(game, draws, prizes)
    cut = int(len(sample.days) * train_share)
    popularity = _fit(game, sample.subset(slice(0, cut)))
    test = sample.subset(slice(cut, None))
    weekdays = rules_for(game, PRIZE_TABLES[game].start).weekdays
    regular = np.array([day.weekday() in weekdays for day in test.days])  # special draws pay differently

    main_log = test.main @ np.log(popularity.main) + test.patterns @ np.log(
        [popularity.consecutive, popularity.birthday])
    bonus_log = test.bonus @ np.log(popularity.bonus)
    main_sensitivity, bonus_sensitivity = _rank_sensitivities(game)
    labels: Dict[int, List[str]] = {}
    for (main_matches, bonus_matches), rank in PRIZE_TABLES[game].ranks.items():
        labels.setdefault(rank, []).append(f"{main_matches} + {bonus_matches}")

    rows = []
    for rank in PAYOUT_RANKS[game]:
        if rank not in test.amounts.columns:
            continue
        amounts = test.amounts[rank].to_numpy(dtype=float)
        paid = regular & (amounts > 0)
        if paid.sum() < 30 or len(np.unique(amounts[paid])) < 20:
            continue  # too few draws, or a fixed amount that is not shared between winners
        expected = main_sensitivity[rank] * main_log + bonus_sensitivity[rank] * bonus_log
        low, high = np.quantile(expected[paid], [1 / 3, 2 / 3])
        unpopular = np.median(amounts[paid & (expected <= low)])
        popular = np.median(amounts[paid & (expected >= high)])
        rows.append({
            "rank": rank, "matches": " or ".join(labels[rank]), "draws": int(paid.sum()),
            "unpopular_median": float(unpopular), "popular_median": float(popular),
            "ratio": float(unpopular / popular),
        })
    return pd.DataFrame(rows)


def least_popular(grids: Sequence[Grid], popularity: Popularity, count: int) -> List[Tuple[Grid, float]]:
    """The `count` distinct grids the fewest players share, with their popularity index."""
    distinct = {(tuple(sorted(numbers)), tuple(sorted(bonus))) for numbers, bonus in grids}
    scored = sorted(((grid, popularity.index(*grid)) for grid in distinct), key=lambda item: (item[1], item[0]))
    return scored[:count]


def unpopular_generator(generate: Generator, popularity: Popularity, pool: int = 10) -> Generator:
    """Wrap a strategy: it proposes `pool` times more grids, the least shared ones are kept."""

    def filtered(training: pd.DataFrame, count: int) -> List[Grid]:
        return [grid for grid, _ in least_popular(generate(training, count * pool), popularity, count)]

    return filtered


def prizes_fingerprint(game: str) -> Tuple[int, str]:
    """Cheap signature of the stored prize data: it changes whenever draws are imported."""
    from sqlalchemy import text

    from src.core.database import get_db_connection

    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Could not connect to database")
    try:
        count, last = conn.execute(
            text("SELECT COUNT(*), MAX(draw_date) FROM draw_prizes WHERE game = :game"),
            {"game": game}).one()
        return int(count), str(last)
    finally:
        conn.close()


def load_prizes(game: str) -> pd.DataFrame:
    """Winners and amounts per rank stored in the database for a game."""
    from sqlalchemy import text

    from src.core.database import get_db_connection

    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Could not connect to database")
    try:
        return pd.read_sql(
            text("SELECT draw_date, rank, winners, amount FROM draw_prizes WHERE game = :game"),
            conn, params={"game": game})
    finally:
        conn.close()

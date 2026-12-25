"""
Prize ranks of Euromillions and French Loto.

A rank is identified by the number of main numbers and bonus numbers (stars or
lucky number) matched. FDJ publishes, for every draw, the amount paid per rank.
"""

from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional, Tuple

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO

# Price of one simple grid, without options (Etoile+, second draw, ...)
DEFAULT_STAKE = {EUROMILLIONS: 2.50, FRENCH_LOTO: 2.20}


@dataclass(frozen=True)
class PrizeTable:
    """Ranks in force from a given draw date: (main matches, bonus matches) -> rank."""

    start: date
    ranks: Dict[Tuple[int, int], int]

    @property
    def rank_count(self) -> int:
        return max(self.ranks.values())


# Only the current tables are described: earlier ones ordered ranks differently.
PRIZE_TABLES = {
    EUROMILLIONS: PrizeTable(date(2016, 9, 27), {
        (5, 2): 1, (5, 1): 2, (5, 0): 3, (4, 2): 4, (4, 1): 5, (3, 2): 6, (4, 0): 7,
        (2, 2): 8, (3, 1): 9, (3, 0): 10, (1, 2): 11, (2, 1): 12, (2, 0): 13,
    }),
    FRENCH_LOTO: PrizeTable(date(2017, 3, 6), {
        (5, 1): 1, (5, 0): 2, (4, 1): 3, (4, 0): 4, (3, 1): 5, (3, 0): 6, (2, 1): 7, (2, 0): 8,
        # Lucky number with at most one main number: the stake is refunded
        (1, 1): 9, (0, 1): 9,
    }),
}


def rank_for(game: str, day: date, main_matches: int, bonus_matches: int) -> Optional[int]:
    """Prize rank won with these matches, or None (no prize, or date before the table)."""
    table = PRIZE_TABLES[game]
    if day < table.start:
        return None
    return table.ranks.get((main_matches, bonus_matches))

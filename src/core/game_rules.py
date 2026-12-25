"""
Game rules over time for Euromillions and French Loto.

Both games changed their number matrix during their history. Statistics and
validation must know which rules applied on a given draw date.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional, Sequence

EUROMILLIONS = "euromillions"
FRENCH_LOTO = "french_loto"


@dataclass(frozen=True)
class RulePeriod:
    """Number matrix and draw calendar valid between two dates (inclusive)."""

    label: str
    start: date
    end: Optional[date]  # None = still in force
    main_count: int
    main_max: int
    bonus_count: int
    bonus_max: int
    weekdays: frozenset  # Monday = 0
    current_formula: bool = True

    def contains(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)


RULES = {
    EUROMILLIONS: [
        RulePeriod("5/50 + 2/9", date(2004, 2, 13), date(2011, 5, 6), 5, 50, 2, 9, frozenset({4})),
        RulePeriod("5/50 + 2/11", date(2011, 5, 10), date(2016, 9, 23), 5, 50, 2, 11, frozenset({1, 4})),
        RulePeriod("5/50 + 2/12", date(2016, 9, 27), None, 5, 50, 2, 12, frozenset({1, 4})),
    ],
    FRENCH_LOTO: [
        # Old formula: 6 numbers out of 49 plus a complementary ball, two draws
        # per draw day. It does not fit the 5 + 1 lucky number schema.
        RulePeriod("6/49 + complementary", date(1976, 5, 19), date(2008, 10, 4), 6, 49, 1, 49,
                   frozenset({2, 5}), current_formula=False),
        RulePeriod("5/49 + 1/10", date(2008, 10, 6), None, 5, 49, 1, 10, frozenset({0, 2, 5})),
    ],
}


# Regular calendar dates with no draw in the official FDJ archives.
NO_DRAW_DATES = {
    EUROMILLIONS: frozenset(),
    # Monday before the November 2019 relaunch: one archive ends on 2019-11-02,
    # the next one starts on 2019-11-06.
    FRENCH_LOTO: frozenset({date(2019, 11, 4)}),
}


def rules_for(game: str, day: date) -> Optional[RulePeriod]:
    """Return the rule period in force for a game on a given day, if any."""
    for period in RULES[game]:
        if period.contains(day):
            return period
    return None


def check_numbers(game: str, day: date, numbers: Sequence[int], bonus: Sequence[int]) -> Optional[str]:
    """Return why a grid or draw breaks the rules in force on a date, or None."""
    rules = rules_for(game, day)
    if rules is None or not rules.current_formula:
        return "no current-formula rules on this date"
    for label, values, count, maximum in (
        ("numbers", numbers, rules.main_count, rules.main_max),
        ("bonus", bonus, rules.bonus_count, rules.bonus_max),
    ):
        if len(values) != count:
            return f"{label}: expected {count} values, got {len(values)}"
        if len(set(values)) != len(values):
            return f"{label}: duplicate values {tuple(values)}"
        if any(v < 1 or v > maximum for v in values):
            return f"{label}: {tuple(values)} outside 1-{maximum}"
    return None


def next_draw_date(game: str, today: date) -> date:
    """First regular draw date on or after a given day."""
    return expected_draw_dates(game, today, today + timedelta(days=14))[0]


def current_formula_start(game: str) -> date:
    """First draw date of the formula still in force (same matrix as today)."""
    return RULES[game][-1].start


def expected_draw_dates(game: str, start: date, end: date) -> List[date]:
    """Regular draw dates of the calendar between two dates (inclusive).

    Special draws (Super Loto, Grand Loto) are outside this calendar.
    """
    days = []
    day = start
    while day <= end:
        period = rules_for(game, day)
        if (period is not None and day.weekday() in period.weekdays
                and day not in NO_DRAW_DATES[game]):
            days.append(day)
        day += timedelta(days=1)
    return days

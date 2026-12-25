"""
Grids actually played and what they won.

A played grid is stored once, for one draw. Its result is never stored: it is
computed from the official draw and the official amount of its prize rank, so
it is always consistent with the draws database.
"""

import json
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

from src.core.database import DrawPrize, EuromillionsDrawing, FrenchLotoDrawing, PlayedGrid
from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, check_numbers
from src.core.prizes import DEFAULT_STAKE, PRIZE_TABLES, rank_for

PENDING = "pending"  # the draw is not in the database yet
LOST = "lost"
WON = "won"

DrawnNumbers = Tuple[Tuple[int, ...], Tuple[int, ...]]  # (numbers, bonus)


@dataclass(frozen=True)
class GridResult:
    grid_id: int
    game: str
    draw_date: date
    numbers: Tuple[int, ...]
    bonus: Tuple[int, ...]
    strategy: Optional[str]
    stake: float
    status: str
    main_matches: Optional[int] = None
    bonus_matches: Optional[int] = None
    rank: Optional[int] = None
    gain: Optional[float] = None  # None while pending, or when the prize amount is unknown


def add_played_grid(
    session,
    game: str,
    draw_date: date,
    numbers: Sequence[int],
    bonus: Sequence[int],
    strategy: Optional[str] = None,
    stake: Optional[float] = None,
    notes: Optional[str] = None,
    today: Optional[date] = None,
) -> int:
    """Store a played grid and return its id. Raises ValueError if it is not playable."""
    if draw_date < PRIZE_TABLES[game].start:
        raise ValueError(f"prizes are only known for draws from {PRIZE_TABLES[game].start}")
    problem = check_numbers(game, draw_date, numbers, bonus)
    if problem:
        raise ValueError(problem)
    stake = DEFAULT_STAKE[game] if stake is None else stake
    if stake <= 0:
        raise ValueError("the stake must be positive")

    grid = PlayedGrid(
        game=game,
        draw_date=draw_date,
        numbers=json.dumps(sorted(int(n) for n in numbers)),
        bonus=json.dumps(sorted(int(b) for b in bonus)),
        strategy=(strategy or "").strip() or None,
        stake=float(stake),
        notes=(notes or "").strip() or None,
        created_at=today or date.today(),
    )
    session.add(grid)
    session.commit()
    return grid.id


def delete_played_grid(session, grid_id: int) -> bool:
    """Delete a played grid. Returns False if it does not exist."""
    grid = session.get(PlayedGrid, grid_id)
    if grid is None:
        return False
    session.delete(grid)
    session.commit()
    return True


def list_played_grids(session) -> List[dict]:
    """Played grids, most recent draw first."""
    grids = session.query(PlayedGrid).order_by(PlayedGrid.draw_date.desc(), PlayedGrid.id.desc()).all()
    return [grid.to_dict() for grid in grids]


def evaluate_grid(grid: dict, drawn: Optional[DrawnNumbers], prizes: Dict[int, float]) -> GridResult:
    """Result of one grid given the official draw and the amounts per rank of that draw."""
    base = dict(
        grid_id=grid["id"], game=grid["game"], draw_date=grid["draw_date"],
        numbers=tuple(grid["numbers"]), bonus=tuple(grid["bonus"]),
        strategy=grid["strategy"], stake=grid["stake"],
    )
    if drawn is None:
        return GridResult(status=PENDING, **base)

    main_matches = len(set(grid["numbers"]) & set(drawn[0]))
    bonus_matches = len(set(grid["bonus"]) & set(drawn[1]))
    rank = rank_for(grid["game"], grid["draw_date"], main_matches, bonus_matches)
    if rank is None:
        return GridResult(status=LOST, main_matches=main_matches, bonus_matches=bonus_matches,
                          gain=0.0, **base)
    return GridResult(status=WON, main_matches=main_matches, bonus_matches=bonus_matches,
                      rank=rank, gain=prizes.get(rank), **base)


def load_results(session) -> List[GridResult]:
    """Every played grid with its result, most recent draw first."""
    grids = list_played_grids(session)
    drawn: Dict[Tuple[str, date], DrawnNumbers] = {}
    prizes: Dict[Tuple[str, date], Dict[int, float]] = {}

    for game, model in ((EUROMILLIONS, EuromillionsDrawing), (FRENCH_LOTO, FrenchLotoDrawing)):
        dates = sorted({g["draw_date"] for g in grids if g["game"] == game})
        if not dates:
            continue
        query = session.query(model).filter(model.date.in_(dates))
        if game == FRENCH_LOTO:  # the main draw only, like the FDJ import
            query = query.filter((model.draw_num == 1) | (model.draw_num.is_(None)))
        for row in query.all():
            bonus = (row.s1, row.s2) if game == EUROMILLIONS else (row.lucky,)
            drawn[(game, row.date)] = ((row.n1, row.n2, row.n3, row.n4, row.n5), bonus)
        rows = session.query(DrawPrize).filter(DrawPrize.game == game, DrawPrize.draw_date.in_(dates)).all()
        for row in rows:
            prizes.setdefault((game, row.draw_date), {})[row.rank] = row.amount

    return [
        evaluate_grid(g, drawn.get((g["game"], g["draw_date"])), prizes.get((g["game"], g["draw_date"]), {}))
        for g in grids
    ]


def summarize(results: Sequence[GridResult]) -> dict:
    """Totals over the grids whose draw is known. Pending grids are only counted."""
    settled = [r for r in results if r.status != PENDING]
    staked = sum(r.stake for r in settled)
    won = sum(r.gain or 0.0 for r in settled)
    return {
        "grids": len(settled),
        "pending": len(results) - len(settled),
        "winning": sum(r.status == WON for r in settled),
        "staked": staked,
        "won": won,
        "net": won - staked,
        "unknown_gains": sum(r.status == WON and r.gain is None for r in settled),
    }

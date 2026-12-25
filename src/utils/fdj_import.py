"""
Import of official draw results from the FDJ archives.

FDJ publishes its draw history as ZIP archives holding one CSV each. This
module downloads them, parses the different CSV layouts, validates every draw
against the rules in force on its date and writes the result to the SQLite
database. The import is idempotent: it can be re-run at any time, it only
inserts missing draws and fixes rows that differ from the official result.
"""

import csv
import io
import logging
import re
import sqlite3
import time
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import requests

from src.core.game_rules import (
    EUROMILLIONS,
    FRENCH_LOTO,
    check_numbers,
    current_formula_start,
    expected_draw_dates,
)
from src.core.prizes import PRIZE_TABLES

logger = logging.getLogger(__name__)

ARCHIVE_URL = (
    "https://www.sto.api.fdj.fr/anonymous/service-draw-info/v3/documentations/"
    "1a2b3c4d-9876-4562-b3fc-2c963f66af{key}6"
)
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class FdjImportError(Exception):
    """An archive could not be downloaded or read."""


@dataclass(frozen=True)
class Archive:
    name: str
    key: str
    live: bool = False  # still receives new draws

    @property
    def url(self) -> str:
        return ARCHIVE_URL.format(key=self.key)


# Euromillions archives before 2014 and the old French Loto formula
# (before October 2008) are not listed: the former are no longer published
# under this scheme, the latter does not fit the 5 + 1 lucky number schema.
ARCHIVES: Dict[str, List[Archive]] = {
    EUROMILLIONS: [
        Archive("euromillions_3", "b"),         # 2014-02 -> 2016-09
        Archive("euromillions_4", "c"),         # 2016-09 -> 2019-02
        Archive("euromillions_201902", "d"),    # 2019-03 -> 2020-01
        Archive("euromillions_202002", "e", live=True),
    ],
    FRENCH_LOTO: [
        Archive("nouveau_loto", "m"),           # 2008-10 -> 2017-03
        Archive("loto2017", "n"),               # 2017-03 -> 2019-02
        Archive("loto_201902", "o"),            # 2019-02 -> 2019-11
        Archive("loto_201911", "p", live=True),
        # Special draws, same 5/49 + 1/10 matrix as the regular game
        Archive("nouveau_superloto", "i"),      # 2009 -> 2017
        Archive("superloto2017", "j"),          # 2017 -> 2018
        Archive("superloto_201907", "k", live=True),
        Archive("lotonoel2017", "f"),           # 2017 -> 2018
        Archive("grandloto_201912", "g", live=True),
    ],
}

# game -> (table, bonus columns, extra equality filter, extra insert columns)
_TABLES = {
    EUROMILLIONS: ("euromillions_drawings", ["s1", "s2"], "", {}),
    FRENCH_LOTO: ("french_loto_drawings", ["lucky"],
                  " AND (draw_num = 1 OR draw_num IS NULL)", {"draw_num": 1}),
}
_BONUS_CSV_COLUMNS = {
    EUROMILLIONS: ["etoile_1", "etoile_2"],
    FRENCH_LOTO: ["numero_chance"],
}
_MAIN_COLUMNS = ["n1", "n2", "n3", "n4", "n5"]
# game -> (winners column, amount column) for a rank
_PRIZE_CSV_COLUMNS = {
    EUROMILLIONS: ("nombre_de_gagnant_au_rang{rank}_Euro_Millions_en_europe",
                   "rapport_du_rang{rank}_Euro_Millions"),
    FRENCH_LOTO: ("nombre_de_gagnant_au_rang{rank}", "rapport_du_rang{rank}"),
}


@dataclass(frozen=True)
class Draw:
    game: str
    day: date
    numbers: Tuple[int, ...]
    bonus: Tuple[int, ...]


@dataclass(frozen=True)
class Prize:
    game: str
    day: date
    rank: int
    winners: Optional[int]
    amount: float  # per winning grid, in euros


@dataclass
class ImportReport:
    inserted: int = 0
    corrected: List[Tuple[date, tuple, tuple]] = field(default_factory=list)  # (day, old, new)
    normalized: int = 0  # same draw, only ball order or day name differed
    unchanged: int = 0
    prizes: int = 0  # prize rows added or changed
    errors: List[str] = field(default_factory=list)

    def merge(self, other: "ImportReport") -> None:
        self.inserted += other.inserted
        self.corrected.extend(other.corrected)
        self.normalized += other.normalized
        self.unchanged += other.unchanged
        self.prizes += other.prizes
        self.errors.extend(other.errors)


@dataclass
class CalendarReport:
    missing: List[date]       # regular draw dates with no row
    off_calendar: List[date]  # rows outside the regular calendar (special draws, bad dates)
    legacy_rows: int          # rows older than the current formula
    last_draw: Optional[date]


def parse_date(raw: str) -> date:
    """Parse the three date formats found in FDJ archives."""
    value = raw.strip()
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date()
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
        return datetime.strptime(value, "%d/%m/%Y").date()
    if re.fullmatch(r"\d{2}/\d{2}/\d{2}", value):
        return datetime.strptime(value, "%d/%m/%y").date()
    raise ValueError(f"unknown date format: {raw!r}")


def validate_draw(draw: Draw) -> Optional[str]:
    """Return why a draw breaks the rules in force on its date, or None."""
    return check_numbers(draw.game, draw.day, draw.numbers, draw.bonus)


def parse_draws(text: str, game: str) -> Tuple[List[Draw], List[str]]:
    """Parse the CSV text of one archive into valid draws and row errors."""
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    wanted = ["date_de_tirage"] + [f"boule_{i}" for i in range(1, 6)] + _BONUS_CSV_COLUMNS[game]
    missing = [c for c in wanted if c not in (reader.fieldnames or [])]
    if missing:
        raise FdjImportError(f"missing columns {missing}")

    draws, errors = [], []
    for line, row in enumerate(reader, start=2):
        raw_date = (row.get("date_de_tirage") or "").strip()
        if not raw_date:
            continue  # blank trailing line
        try:
            draw = Draw(
                game=game,
                day=parse_date(raw_date),
                numbers=tuple(int(row[f"boule_{i}"]) for i in range(1, 6)),
                bonus=tuple(int(row[c]) for c in _BONUS_CSV_COLUMNS[game]),
            )
        except (ValueError, TypeError) as exc:
            errors.append(f"line {line}: {exc}")
            continue
        problem = validate_draw(draw)
        if problem:
            errors.append(f"line {line} ({draw.day}): {problem}")
            continue
        draws.append(draw)
    return draws, errors


def _amount(raw: Optional[str]) -> float:
    return float((raw or "").strip().replace(" ", "").replace(",", "."))


def parse_prizes(text: str, game: str) -> Tuple[List[Prize], List[str]]:
    """Parse the amount paid per rank for the draws under the current prize table.

    Archives of older formulas have another rank layout and give nothing.
    """
    table = PRIZE_TABLES[game]
    winners_column, amount_column = _PRIZE_CSV_COLUMNS[game]
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    fields = reader.fieldnames or []
    ranks = range(1, table.rank_count + 1)
    if (any(amount_column.format(rank=r) not in fields for r in ranks)
            or amount_column.format(rank=table.rank_count + 1) in fields):
        return [], []

    prizes, errors = [], []
    for line, row in enumerate(reader, start=2):
        raw_date = (row.get("date_de_tirage") or "").strip()
        if not raw_date:
            continue
        try:
            day = parse_date(raw_date)
            if day < table.start:
                continue
            row_prizes = []
            for rank in ranks:
                raw_winners = (row.get(winners_column.format(rank=rank)) or "").strip()
                row_prizes.append(Prize(
                    game=game, day=day, rank=rank,
                    winners=int(raw_winners) if raw_winners else None,
                    amount=_amount(row[amount_column.format(rank=rank)]),
                ))
            prizes.extend(row_prizes)  # all the ranks of a draw, or none
        except (ValueError, TypeError) as exc:
            errors.append(f"line {line}: prizes: {exc}")
    return prizes, errors


def read_csv_from_zip(content: bytes) -> str:
    """Return the decoded text of the single CSV held in an archive."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = [n for n in archive.namelist() if n.lower().endswith(".csv")]
            if len(names) != 1:
                raise FdjImportError(f"expected one CSV in archive, found {names}")
            raw = archive.read(names[0])
    except zipfile.BadZipFile as exc:
        raise FdjImportError(f"not a ZIP archive: {exc}") from exc
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def fetch_archive(archive: Archive, attempts: int = 4, pause: float = 1.0) -> bytes:
    """Download an archive. The endpoint answers 404 at random: retry."""
    last_error = "no attempt made"
    for attempt in range(attempts):
        try:
            response = requests.get(archive.url, timeout=30)
            if response.status_code == 200:
                return response.content
            last_error = f"HTTP {response.status_code}"
        except requests.exceptions.RequestException as exc:
            last_error = str(exc)
        if attempt < attempts - 1:
            time.sleep(pause * (attempt + 1))
    raise FdjImportError(f"{archive.name}: download failed ({last_error})")


def upsert_draws(conn: sqlite3.Connection, draws: Iterable[Draw]) -> ImportReport:
    """Insert missing draws and align existing rows with the official result."""
    report = ImportReport()
    for draw in draws:
        table, bonus_columns, extra_filter, extra_insert = _TABLES[draw.game]
        value_columns = _MAIN_COLUMNS + bonus_columns
        day = draw.day.isoformat()
        day_name = DAY_NAMES[draw.day.weekday()]
        values = draw.numbers + draw.bonus

        existing = conn.execute(
            f"SELECT id, day_of_week, {', '.join(value_columns)} FROM {table} "
            f"WHERE date = ?{extra_filter}",
            (day,),
        ).fetchone()

        if existing is None:
            columns = ["date", "day_of_week"] + value_columns + list(extra_insert)
            conn.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) "
                f"VALUES ({', '.join('?' * len(columns))})",
                (day, day_name) + values + tuple(extra_insert.values()),
            )
            report.inserted += 1
            continue

        row_id, old_day_name, old_values = existing[0], existing[1], tuple(existing[2:])
        if old_values == values and old_day_name == day_name:
            report.unchanged += 1
            continue

        conn.execute(
            f"UPDATE {table} SET day_of_week = ?, "
            f"{', '.join(c + ' = ?' for c in value_columns)} WHERE id = ?",
            (day_name,) + values + (row_id,),
        )
        main = len(draw.numbers)
        same_draw = (
            sorted(old_values[:main]) == sorted(draw.numbers)
            and sorted(old_values[main:]) == sorted(draw.bonus)
        )
        if same_draw:
            report.normalized += 1
        else:
            report.corrected.append((draw.day, old_values, values))
    return report


def upsert_prizes(conn: sqlite3.Connection, prizes: Iterable[Prize]) -> int:
    """Store prize amounts. Returns the number of rows added or changed."""
    from sqlalchemy.dialects import sqlite as sqlite_dialect
    from sqlalchemy.schema import CreateTable

    from src.core.database import DrawPrize  # single definition of the table

    conn.execute(str(CreateTable(DrawPrize.__table__, if_not_exists=True)
                     .compile(dialect=sqlite_dialect.dialect())))
    before = conn.total_changes
    conn.executemany(
        "INSERT INTO draw_prizes (game, draw_date, rank, winners, amount) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (game, draw_date, rank) DO UPDATE SET "
        "winners = excluded.winners, amount = excluded.amount "
        "WHERE draw_prizes.winners IS NOT excluded.winners "
        "OR draw_prizes.amount IS NOT excluded.amount",
        [(p.game, p.day.isoformat(), p.rank, p.winners, p.amount) for p in prizes],
    )
    return conn.total_changes - before


def import_archives(
    game: str,
    db_path: str,
    full: bool = False,
    fetch: Callable[[Archive], bytes] = fetch_archive,
) -> ImportReport:
    """Download the archives of a game and import them in one transaction.

    By default only the archives still receiving draws are read; `full`
    reads the whole published history (fills gaps, fixes wrong rows).
    """
    report = ImportReport()
    by_day: Dict[date, Draw] = {}
    prizes_by_day: Dict[date, List[Prize]] = {}
    for archive in ARCHIVES[game]:
        if not (full or archive.live):
            continue
        logger.info("Reading %s", archive.name)
        text = read_csv_from_zip(fetch(archive))
        parsed, errors = parse_draws(text, game)
        archive_prizes, prize_errors = parse_prizes(text, game)
        # Same rule as the draws: the first archive listed wins for a date.
        new_days = {p.day for p in archive_prizes} - set(prizes_by_day)
        for prize in archive_prizes:
            if prize.day in new_days:
                prizes_by_day.setdefault(prize.day, []).append(prize)
        report.errors.extend(f"{archive.name}: {e}" for e in errors + prize_errors)
        for draw in parsed:
            # One row per date in the schema: the first archive listed wins.
            known = by_day.setdefault(draw.day, draw)
            if (sorted(known.numbers), sorted(known.bonus)) != (
                    sorted(draw.numbers), sorted(draw.bonus)):
                report.errors.append(f"{archive.name}: {draw.day} conflicts with another archive")

    if not by_day:
        # An empty or fully rejected archive means the source changed: fail loudly.
        raise FdjImportError(f"no valid draw found for {game}: {report.errors[:3]}")

    conn = sqlite3.connect(db_path)
    try:
        with conn:  # commit on success, roll back on error
            report.merge(upsert_draws(conn, [by_day[day] for day in sorted(by_day)]))
            report.prizes = upsert_prizes(
                conn, [p for day in sorted(prizes_by_day) if day in by_day for p in prizes_by_day[day]])
    finally:
        conn.close()
    return report


def check_calendar(conn: sqlite3.Connection, game: str) -> CalendarReport:
    """Compare stored draws of the current formula with the draw calendar."""
    table = _TABLES[game][0]
    stored = sorted(
        date.fromisoformat(str(row[0])[:10])
        for row in conn.execute(f"SELECT date FROM {table}")
    )
    # Euromillions rules changed twice but its whole history fits the schema.
    start = current_formula_start(game) if game == FRENCH_LOTO else date(2004, 2, 13)
    current = [d for d in stored if d >= start]
    if not current:
        return CalendarReport([], [], len(stored), None)
    expected = set(expected_draw_dates(game, start, current[-1]))
    have = set(current)
    return CalendarReport(
        missing=sorted(expected - have),
        off_calendar=sorted(have - expected),
        legacy_rows=len(stored) - len(current),
        last_draw=current[-1],
    )

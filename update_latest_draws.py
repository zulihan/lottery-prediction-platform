#!/usr/bin/env python3
"""
Update the draws database from the official FDJ archives.

    python update_latest_draws.py           # latest archives: new draws only
    python update_latest_draws.py --full    # whole history: fill gaps, fix rows
    python update_latest_draws.py --check   # report calendar gaps, no download
"""

import argparse
import logging
import sqlite3

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO
from src.utils.fdj_import import ImportReport, check_calendar, import_archives

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DB_PATH = 'lottery_predictions.db'
GAMES = {EUROMILLIONS: "Euromillions", FRENCH_LOTO: "French Loto"}


def _log_report(label: str, report: ImportReport) -> None:
    logger.info(
        "%s: %d new, %d corrected, %d normalized, %d unchanged, %d prize rows updated",
        label, report.inserted, len(report.corrected), report.normalized, report.unchanged,
        report.prizes,
    )
    for day, old, new in report.corrected:
        logger.warning("%s %s corrected: %s -> %s", label, day, old, new)
    for error in report.errors:
        logger.warning("%s skipped row: %s", label, error)


def _log_calendar(label: str, game: str, db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        calendar = check_calendar(conn, game)
    finally:
        conn.close()
    logger.info(
        "%s: last draw %s, %d missing, %d outside the regular calendar, %d legacy rows",
        label, calendar.last_draw, len(calendar.missing),
        len(calendar.off_calendar), calendar.legacy_rows,
    )
    if calendar.missing:
        logger.warning("%s missing draws: %s", label, ", ".join(map(str, calendar.missing[:20])))
    # Special draws (Super Loto, Grand Loto) make this list normal for the Loto.
    if calendar.off_calendar and game == EUROMILLIONS:
        logger.warning("%s rows outside the calendar: %s", label,
                       ", ".join(map(str, calendar.off_calendar[:20])))


def update_game(game: str, full: bool = False, db_path: str = DB_PATH) -> ImportReport:
    """Import the draws of one game and log what changed."""
    report = import_archives(game, db_path, full=full)
    _log_report(GAMES[game], report)
    return report


def _changed(report: ImportReport) -> int:
    return report.inserted + len(report.corrected)


def update_euromillions() -> int:
    """Import the latest Euromillions draws. Returns the number of new or corrected draws."""
    return _changed(update_game(EUROMILLIONS))


def update_french_loto() -> int:
    """Import the latest French Loto draws. Returns the number of new or corrected draws."""
    return _changed(update_game(FRENCH_LOTO))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="read every published archive")
    parser.add_argument("--check", action="store_true", help="only report calendar gaps")
    parser.add_argument("--db", default=DB_PATH, help="SQLite database path")
    args = parser.parse_args()

    for game, label in GAMES.items():
        if not args.check:
            update_game(game, full=args.full, db_path=args.db)
        _log_calendar(label, game, args.db)


if __name__ == "__main__":
    main()

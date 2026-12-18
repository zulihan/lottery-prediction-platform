"""
Tests for the FDJ archive import (no network access).
"""

import io
import sqlite3
import zipfile
from datetime import date

import pytest

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, expected_draw_dates, rules_for
from src.utils import fdj_import
from src.utils.fdj_import import (
    ARCHIVES,
    Archive,
    Draw,
    FdjImportError,
    check_calendar,
    fetch_archive,
    import_archives,
    parse_date,
    parse_draws,
    read_csv_from_zip,
    upsert_draws,
    validate_draw,
)

EURO_CSV = (
    "annee_numero_de_tirage;jour_de_tirage;date_de_tirage;boule_1;boule_2;boule_3;"
    "boule_4;boule_5;etoile_1;etoile_2;\n"
    "26100;MARDI;15/12/2026;43;25;50;19;11;2;6;\n"
    "2016077;VENDREDI;23/09/16;14;39;42;49;16;9;3;\n"
    "\n"
)
LOTO_CSV = (
    "annee_numero_de_tirage;jour_de_tirage;date_de_tirage;boule_1;boule_2;boule_3;"
    "boule_4;boule_5;numero_chance;\n"
    "26150;MERCREDI;16/12/2026;33;22;3;35;37;6;\n"
    "26149;LUNDI;14/12/2026;1;2;3;4;5;10;\n"
)


def make_zip(text: str, name: str = "draws.csv", encoding: str = "utf-8") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, text.encode(encoding))
    return buffer.getvalue()


@pytest.fixture
def db_path(tmp_path):
    """Empty SQLite database with the two drawings tables."""
    path = str(tmp_path / "draws.db")
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE euromillions_drawings (
            id INTEGER PRIMARY KEY, date DATE NOT NULL UNIQUE, day_of_week VARCHAR(20),
            n1 INTEGER NOT NULL, n2 INTEGER NOT NULL, n3 INTEGER NOT NULL,
            n4 INTEGER NOT NULL, n5 INTEGER NOT NULL, s1 INTEGER NOT NULL, s2 INTEGER NOT NULL);
        CREATE TABLE french_loto_drawings (
            id INTEGER PRIMARY KEY, date DATE NOT NULL, draw_num INTEGER, day_of_week VARCHAR(20),
            n1 INTEGER NOT NULL, n2 INTEGER NOT NULL, n3 INTEGER NOT NULL,
            n4 INTEGER NOT NULL, n5 INTEGER NOT NULL, lucky INTEGER NOT NULL,
            UNIQUE (date, draw_num));
        """
    )
    conn.commit()
    conn.close()
    return path


def rows(db_path, table):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(f"SELECT * FROM {table} ORDER BY date").fetchall()
    finally:
        conn.close()


@pytest.mark.unit
class TestGameRules:
    def test_euromillions_star_range_follows_the_date(self):
        assert rules_for(EUROMILLIONS, date(2010, 1, 1)).bonus_max == 9
        assert rules_for(EUROMILLIONS, date(2015, 1, 6)).bonus_max == 11
        assert rules_for(EUROMILLIONS, date(2026, 12, 15)).bonus_max == 12

    def test_old_loto_formula_is_flagged(self):
        assert rules_for(FRENCH_LOTO, date(2000, 1, 1)).current_formula is False
        assert rules_for(FRENCH_LOTO, date(2008, 10, 6)).current_formula is True

    def test_expected_draw_dates_follow_the_calendar(self):
        # Euromillions added the Tuesday draw on 2011-05-10.
        assert expected_draw_dates(EUROMILLIONS, date(2011, 5, 2), date(2011, 5, 13)) == [
            date(2011, 5, 6), date(2011, 5, 10), date(2011, 5, 13)]
        assert expected_draw_dates(FRENCH_LOTO, date(2026, 12, 14), date(2026, 12, 20)) == [
            date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 19)]
        # No draw on the Monday before the November 2019 relaunch.
        assert expected_draw_dates(FRENCH_LOTO, date(2019, 11, 2), date(2019, 11, 6)) == [
            date(2019, 11, 2), date(2019, 11, 6)]


@pytest.mark.unit
class TestParsing:
    @pytest.mark.parametrize("raw, expected", [
        ("15/12/2026", date(2026, 12, 15)),
        ("23/09/16", date(2016, 9, 23)),
        ("20081004", date(2008, 10, 4)),
        (" 04/02/2014 ", date(2014, 2, 4)),
    ])
    def test_parse_date_formats(self, raw, expected):
        assert parse_date(raw) == expected

    def test_parse_date_rejects_unknown_format(self):
        with pytest.raises(ValueError):
            parse_date("2026-12-15")

    def test_parse_euromillions(self):
        draws, errors = parse_draws(EURO_CSV, EUROMILLIONS)
        assert errors == []
        assert draws == [
            Draw(EUROMILLIONS, date(2026, 12, 15), (43, 25, 50, 19, 11), (2, 6)),
            Draw(EUROMILLIONS, date(2016, 9, 23), (14, 39, 42, 49, 16), (9, 3)),
        ]

    def test_parse_french_loto(self):
        draws, errors = parse_draws(LOTO_CSV, FRENCH_LOTO)
        assert errors == []
        assert draws[0] == Draw(FRENCH_LOTO, date(2026, 12, 16), (33, 22, 3, 35, 37), (6,))

    def test_invalid_rows_are_reported_not_imported(self):
        text = LOTO_CSV + "x;LUNDI;07/12/2026;1;2;3;4;4;6;\nx;LUNDI;bad;1;2;3;4;5;6;\n"
        draws, errors = parse_draws(text, FRENCH_LOTO)
        assert len(draws) == 2
        assert len(errors) == 2
        assert "duplicate" in errors[0]

    def test_missing_columns_raise(self):
        with pytest.raises(FdjImportError):
            parse_draws("date_de_tirage;boule_1\n15/12/2026;1\n", EUROMILLIONS)

    @pytest.mark.parametrize("draw, fragment", [
        (Draw(EUROMILLIONS, date(2015, 1, 6), (1, 2, 3, 4, 5), (1, 12)), "outside 1-11"),
        (Draw(EUROMILLIONS, date(2026, 12, 15), (1, 2, 3, 4, 51), (1, 2)), "outside 1-50"),
        (Draw(FRENCH_LOTO, date(2026, 12, 16), (1, 2, 3, 4, 5), (11,)), "outside 1-10"),
        (Draw(FRENCH_LOTO, date(2000, 1, 1), (1, 2, 3, 4, 5), (6,)), "no current-formula"),
        (Draw(FRENCH_LOTO, date(2026, 12, 16), (1, 2, 3, 4), (6,)), "expected 5"),
    ])
    def test_validate_draw_rejects(self, draw, fragment):
        assert fragment in validate_draw(draw)

    def test_validate_draw_accepts_star_12_after_2016(self):
        assert validate_draw(Draw(EUROMILLIONS, date(2016, 9, 27), (1, 2, 3, 4, 5), (2, 12))) is None


@pytest.mark.unit
class TestArchives:
    def test_read_csv_falls_back_to_latin1(self):
        text = "numéro;date_de_tirage\n1;15/12/2026\n"
        assert read_csv_from_zip(make_zip(text, encoding="latin-1")) == text

    def test_read_csv_requires_a_single_csv(self):
        with pytest.raises(FdjImportError):
            read_csv_from_zip(make_zip("x", name="readme.txt"))
        with pytest.raises(FdjImportError):
            read_csv_from_zip(b"not a zip")

    def test_fetch_retries_then_succeeds(self, monkeypatch):
        answers = iter([(404, b""), (200, b"zip")])

        class Response:
            def __init__(self, status, content):
                self.status_code, self.content = status, content

        monkeypatch.setattr(fdj_import.requests, "get", lambda url, timeout: Response(*next(answers)))
        assert fetch_archive(Archive("a", "e"), pause=0) == b"zip"

    def test_fetch_gives_up(self, monkeypatch):
        class Response:
            status_code, content = 404, b""

        monkeypatch.setattr(fdj_import.requests, "get", lambda url, timeout: Response())
        with pytest.raises(FdjImportError, match="HTTP 404"):
            fetch_archive(Archive("a", "e"), attempts=2, pause=0)

    def test_every_game_has_a_live_archive(self):
        for archives in ARCHIVES.values():
            assert any(a.live for a in archives)
            assert len({a.key for a in archives}) == len(archives)


@pytest.mark.database
class TestImport:
    def run(self, db_path, game, text, full=False):
        return import_archives(game, db_path, full=full, fetch=lambda archive: make_zip(text))

    def test_import_is_idempotent(self, db_path):
        first = self.run(db_path, EUROMILLIONS, EURO_CSV)
        assert (first.inserted, first.unchanged) == (2, 0)
        second = self.run(db_path, EUROMILLIONS, EURO_CSV)
        assert (second.inserted, second.unchanged, second.normalized) == (0, 2, 0)
        stored = rows(db_path, "euromillions_drawings")
        assert len(stored) == 2
        assert stored[1][1:] == ("2026-12-15", "Tuesday", 43, 25, 50, 19, 11, 2, 6)

    def test_wrong_row_is_corrected(self, db_path):
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO french_loto_drawings (date, draw_num, n1, n2, n3, n4, n5, lucky) "
            "VALUES ('2026-12-16', 1, 33, 22, 3, 35, 37, 9)")
        conn.commit()
        conn.close()
        report = self.run(db_path, FRENCH_LOTO, LOTO_CSV)
        assert report.inserted == 1
        assert report.corrected == [
            (date(2026, 12, 16), (33, 22, 3, 35, 37, 9), (33, 22, 3, 35, 37, 6))]
        assert rows(db_path, "french_loto_drawings")[1][-1] == 6

    def test_reordered_row_is_normalized_not_corrected(self, db_path):
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO french_loto_drawings (date, draw_num, n1, n2, n3, n4, n5, lucky) "
            "VALUES ('2026-12-16', 1, 3, 22, 33, 35, 37, 6)")
        conn.commit()
        conn.close()
        report = self.run(db_path, FRENCH_LOTO, LOTO_CSV)
        assert report.corrected == []
        assert report.normalized == 1
        assert rows(db_path, "french_loto_drawings")[1][4:9] == (33, 22, 3, 35, 37)

    def test_default_run_reads_only_live_archives(self, db_path):
        seen = []

        def fetch(archive):
            seen.append(archive.name)
            return make_zip(LOTO_CSV)

        import_archives(FRENCH_LOTO, db_path, fetch=fetch)
        assert seen == [a.name for a in ARCHIVES[FRENCH_LOTO] if a.live]
        seen.clear()
        import_archives(FRENCH_LOTO, db_path, full=True, fetch=fetch)
        assert seen == [a.name for a in ARCHIVES[FRENCH_LOTO]]

    def test_conflicting_archives_keep_the_first_and_report(self, db_path):
        texts = iter([LOTO_CSV, LOTO_CSV.replace(";6;", ";7;")] + [LOTO_CSV] * 10)
        report = import_archives(FRENCH_LOTO, db_path, fetch=lambda a: make_zip(next(texts)))
        assert any("conflicts" in e for e in report.errors)
        assert rows(db_path, "french_loto_drawings")[1][-1] == 6

    def test_failed_download_leaves_the_database_untouched(self, db_path):
        def fetch(archive):
            raise FdjImportError("down")

        with pytest.raises(FdjImportError):
            import_archives(EUROMILLIONS, db_path, fetch=fetch)
        assert rows(db_path, "euromillions_drawings") == []

    def test_failed_write_is_rolled_back(self, db_path, monkeypatch):
        real_upsert = fdj_import.upsert_draws

        def upsert_then_fail(conn, draws):
            real_upsert(conn, draws)
            raise RuntimeError("disk full")

        monkeypatch.setattr(fdj_import, "upsert_draws", upsert_then_fail)
        with pytest.raises(RuntimeError):
            self.run(db_path, EUROMILLIONS, EURO_CSV)
        assert rows(db_path, "euromillions_drawings") == []

    def test_archive_without_valid_draw_raises(self, db_path):
        header = LOTO_CSV.splitlines()[0]
        with pytest.raises(FdjImportError, match="no valid draw"):
            self.run(db_path, FRENCH_LOTO, header + "\nx;LUNDI;14/12/2026;1;2;3;4;5;99;\n")

    def test_same_draw_in_another_order_is_not_a_conflict(self, db_path):
        reordered = LOTO_CSV.replace("33;22;3;35;37", "3;22;33;35;37")
        texts = iter([LOTO_CSV, reordered, LOTO_CSV])
        report = import_archives(FRENCH_LOTO, db_path, fetch=lambda a: make_zip(next(texts)))
        assert report.errors == []

    def test_row_without_draw_num_is_updated_not_duplicated(self, db_path):
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO french_loto_drawings (date, n1, n2, n3, n4, n5, lucky) "
            "VALUES ('2026-12-16', 33, 22, 3, 35, 37, 6)")
        conn.commit()
        conn.close()
        report = self.run(db_path, FRENCH_LOTO, LOTO_CSV)
        assert report.inserted == 1
        assert len(rows(db_path, "french_loto_drawings")) == 2

    def test_check_calendar_reports_gaps_and_odd_dates(self, db_path):
        conn = sqlite3.connect(db_path)
        upsert_draws(conn, [
            Draw(FRENCH_LOTO, date(2026, 12, 12), (1, 2, 3, 4, 5), (1,)),   # Saturday
            Draw(FRENCH_LOTO, date(2026, 12, 13), (1, 2, 3, 4, 5), (1,)),   # Sunday: special
            Draw(FRENCH_LOTO, date(2026, 12, 16), (1, 2, 3, 4, 5), (1,)),   # Wednesday
        ])
        conn.execute(
            "INSERT INTO french_loto_drawings (date, draw_num, n1, n2, n3, n4, n5, lucky) "
            "VALUES ('2000-01-01', 1, 1, 2, 3, 4, 5, 31)")
        report = check_calendar(conn, FRENCH_LOTO)
        conn.close()
        assert date(2026, 12, 14) in report.missing
        assert report.off_calendar == [date(2026, 12, 13)]
        assert report.legacy_rows == 1
        assert report.last_draw == date(2026, 12, 16)

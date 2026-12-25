"""
Tests for prize ranks, prize import and played grids.
"""

import io
import sqlite3
import zipfile
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.database import Base, DrawPrize, EuromillionsDrawing, FrenchLotoDrawing
from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO, next_draw_date
from src.core.played_grids import (
    LOST,
    PENDING,
    WON,
    add_played_grid,
    delete_played_grid,
    evaluate_grid,
    list_played_grids,
    load_results,
    summarize,
)
from src.core.prizes import DEFAULT_STAKE, PRIZE_TABLES, rank_for
from src.utils.backtesting import is_winning
from src.utils.fdj_import import import_archives, parse_prizes, upsert_prizes

LOTO_HEADER = (
    "date_de_tirage;boule_1;boule_2;boule_3;boule_4;boule_5;numero_chance;"
    + "".join(f"nombre_de_gagnant_au_rang{r};rapport_du_rang{r};" for r in range(1, 10))
)
LOTO_ROW = "16/12/2026;33;22;3;35;37;6;0;3000000,00;0;167200,30;33;6303,30;252;584,00;1317;66,70;13500;23,40;19947;12,30;194960;5,00;308748;2,20;"
LOTO_CSV = f"{LOTO_HEADER}\n{LOTO_ROW}\n"


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    yield db
    db.close()


@pytest.mark.unit
class TestPrizeRanks:
    @pytest.mark.parametrize("game, matches, rank", [
        (EUROMILLIONS, (5, 2), 1), (EUROMILLIONS, (3, 2), 6), (EUROMILLIONS, (4, 0), 7),
        (EUROMILLIONS, (2, 0), 13), (EUROMILLIONS, (1, 1), None), (EUROMILLIONS, (0, 2), None),
        (FRENCH_LOTO, (5, 1), 1), (FRENCH_LOTO, (2, 0), 8), (FRENCH_LOTO, (0, 1), 9),
        (FRENCH_LOTO, (1, 1), 9), (FRENCH_LOTO, (1, 0), None),
    ])
    def test_rank_for(self, game, matches, rank):
        assert rank_for(game, date(2026, 12, 15), *matches) == rank

    def test_no_rank_before_the_prize_table(self):
        assert rank_for(EUROMILLIONS, date(2015, 1, 6), 5, 2) is None

    @pytest.mark.parametrize("game, bonus_count", [(EUROMILLIONS, 2), (FRENCH_LOTO, 1)])
    def test_ranks_agree_with_the_backtest_win_rule(self, game, bonus_count):
        for main in range(6):
            for bonus in range(bonus_count + 1):
                has_rank = rank_for(game, date(2026, 12, 15), main, bonus) is not None
                assert has_rank == is_winning(game, main, bonus), (main, bonus)

    def test_every_rank_is_reachable(self):
        for table in PRIZE_TABLES.values():
            assert set(table.ranks.values()) == set(range(1, table.rank_count + 1))

    def test_next_draw_date(self):
        assert next_draw_date(EUROMILLIONS, date(2026, 12, 19)) == date(2026, 12, 22)  # Saturday -> Tuesday
        assert next_draw_date(FRENCH_LOTO, date(2026, 12, 19)) == date(2026, 12, 19)   # draw day itself


@pytest.mark.unit
class TestPrizeImport:
    def test_parse_prizes_reads_every_rank(self):
        prizes, errors = parse_prizes(LOTO_CSV, FRENCH_LOTO)
        assert errors == []
        assert [p.rank for p in prizes] == list(range(1, 10))
        assert (prizes[2].winners, prizes[2].amount) == (33, 6303.30)
        assert prizes[8].amount == 2.20
        assert {p.day for p in prizes} == {date(2026, 12, 16)}

    def test_archives_with_another_rank_layout_give_nothing(self):
        six_ranks = ("date_de_tirage;" + "".join(f"rapport_du_rang{r};" for r in range(1, 7))
                     + "\n04/03/2017;0;1;2;3;4;5;\n")
        assert parse_prizes(six_ranks, FRENCH_LOTO) == ([], [])

    def test_draws_before_the_prize_table_are_skipped(self):
        old = LOTO_CSV.replace("16/12/2026", "04/03/2017")
        assert parse_prizes(old, FRENCH_LOTO) == ([], [])

    def test_bad_amount_is_reported(self):
        prizes, errors = parse_prizes(LOTO_CSV.replace("6303,30", "n/a"), FRENCH_LOTO)
        assert len(errors) == 1 and "prizes" in errors[0]

    def test_short_row_is_reported_and_gives_no_partial_ranks(self):
        short = f"{LOTO_HEADER}\n16/12/2026;33;22;3;35;37;6;0;3000000,00;0\n"
        prizes, errors = parse_prizes(short, FRENCH_LOTO)
        assert prizes == [] and len(errors) == 1

    def test_parse_prizes_euromillions_uses_the_european_winners(self):
        header = "date_de_tirage;" + "".join(
            f"nombre_de_gagnant_au_rang{r}_Euro_Millions_en_france;"
            f"nombre_de_gagnant_au_rang{r}_Euro_Millions_en_europe;"
            f"rapport_du_rang{r}_Euro_Millions;" for r in range(1, 14))
        row = "15/12/2026;" + "".join(f"{r};{r * 10};{r},50;" for r in range(1, 14))
        prizes, errors = parse_prizes(f"{header}\n{row}\n", EUROMILLIONS)
        assert errors == []
        assert [(p.rank, p.winners, p.amount) for p in prizes][-1] == (13, 130, 13.5)
        assert len(prizes) == 13

    def test_upsert_prizes_is_idempotent_and_updates_changes(self):
        conn = sqlite3.connect(":memory:")
        prizes, _ = parse_prizes(LOTO_CSV, FRENCH_LOTO)
        assert upsert_prizes(conn, prizes) == 9
        assert upsert_prizes(conn, prizes) == 0
        changed, _ = parse_prizes(LOTO_CSV.replace("584,00", "600,00"), FRENCH_LOTO)
        assert upsert_prizes(conn, changed) == 1
        assert conn.execute("SELECT amount FROM draw_prizes WHERE rank = 4").fetchone() == (600.0,)
        assert conn.execute("SELECT COUNT(*) FROM draw_prizes").fetchone() == (9,)

    def test_import_archives_stores_prizes_with_the_draws(self, tmp_path):
        path = str(tmp_path / "draws.db")
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        engine.dispose()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("loto.csv", LOTO_CSV)

        report = import_archives(FRENCH_LOTO, path, fetch=lambda a: buffer.getvalue())

        assert (report.inserted, report.prizes) == (1, 9)
        again = import_archives(FRENCH_LOTO, path, fetch=lambda a: buffer.getvalue())
        assert (again.inserted, again.prizes) == (0, 0)


    def test_first_archive_wins_for_prizes_of_the_same_date(self, tmp_path, monkeypatch):
        from src.utils import fdj_import

        path = str(tmp_path / "draws.db")
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        engine.dispose()
        monkeypatch.setitem(fdj_import.ARCHIVES, FRENCH_LOTO, [
            fdj_import.Archive("first", "a", live=True), fdj_import.Archive("second", "b", live=True)])
        texts = {"first": LOTO_CSV, "second": LOTO_CSV.replace("584,00", "600,00")}

        def fetch(archive):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as zipped:
                zipped.writestr("loto.csv", texts[archive.name])
            return buffer.getvalue()

        assert import_archives(FRENCH_LOTO, path, fetch=fetch).prizes == 9
        assert import_archives(FRENCH_LOTO, path, fetch=fetch).prizes == 0  # settles
        conn = sqlite3.connect(path)
        assert conn.execute("SELECT amount FROM draw_prizes WHERE rank = 4").fetchall() == [(584.0,)]
        conn.close()


@pytest.mark.database
class TestPlayedGrids:
    DRAW_DAY = date(2026, 12, 16)

    def add_draw_and_prizes(self, session):
        session.add(FrenchLotoDrawing(date=self.DRAW_DAY, draw_num=1, n1=33, n2=22, n3=3, n4=35, n5=37, lucky=6))
        for rank, amount in {6: 23.40, 8: 5.00, 9: 2.20}.items():
            session.add(DrawPrize(game=FRENCH_LOTO, draw_date=self.DRAW_DAY, rank=rank, amount=amount))
        session.commit()

    def test_add_and_list(self, session):
        grid_id = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [37, 3, 22, 10, 11], [6],
                                  strategy=" Frequency ", today=date(2026, 12, 15))
        [grid] = list_played_grids(session)
        assert grid["id"] == grid_id
        assert grid["numbers"] == [3, 10, 11, 22, 37]  # stored sorted
        assert grid["strategy"] == "Frequency"
        assert grid["stake"] == DEFAULT_STAKE[FRENCH_LOTO]
        assert grid["created_at"] == date(2026, 12, 15)

    @pytest.mark.parametrize("numbers, bonus, day, message", [
        ([1, 2, 3, 4], [6], date(2026, 12, 16), "expected 5"),
        ([1, 2, 3, 4, 4], [6], date(2026, 12, 16), "duplicate"),
        ([1, 2, 3, 4, 50], [6], date(2026, 12, 16), "outside 1-49"),
        ([1, 2, 3, 4, 5], [11], date(2026, 12, 16), "outside 1-10"),
        ([1, 2, 3, 4, 5], [6], date(2016, 1, 2), "prizes are only known"),
    ])
    def test_invalid_grids_are_rejected(self, session, numbers, bonus, day, message):
        with pytest.raises(ValueError, match=message):
            add_played_grid(session, FRENCH_LOTO, day, numbers, bonus)
        assert list_played_grids(session) == []

    def test_stake_must_be_positive(self, session):
        with pytest.raises(ValueError, match="stake"):
            add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [1, 2, 3, 4, 5], [6], stake=0)

    def test_delete(self, session):
        grid_id = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [1, 2, 3, 4, 5], [6])
        assert delete_played_grid(session, grid_id) is True
        assert delete_played_grid(session, grid_id) is False
        assert list_played_grids(session) == []

    def test_results_follow_the_official_draw_and_prizes(self, session):
        self.add_draw_and_prizes(session)
        three = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [33, 22, 3, 1, 2], [1])    # 3 + 0
        refund = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [33, 1, 2, 4, 5], [6])    # 1 + lucky
        nothing = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [33, 1, 2, 4, 5], [1])   # 1 + 0
        unknown = add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [33, 22, 3, 35, 2], [1])  # rank 4, no amount
        future = add_played_grid(session, FRENCH_LOTO, date(2026, 12, 19), [1, 2, 3, 4, 5], [6])

        by_id = {r.grid_id: r for r in load_results(session)}

        assert (by_id[three].status, by_id[three].rank, by_id[three].gain) == (WON, 6, 23.40)
        assert (by_id[three].main_matches, by_id[three].bonus_matches) == (3, 0)
        assert (by_id[refund].status, by_id[refund].rank, by_id[refund].gain) == (WON, 9, 2.20)
        assert (by_id[nothing].status, by_id[nothing].rank, by_id[nothing].gain) == (LOST, None, 0.0)
        assert (by_id[unknown].status, by_id[unknown].rank, by_id[unknown].gain) == (WON, 4, None)
        assert (by_id[future].status, by_id[future].gain) == (PENDING, None)

        summary = summarize(list(by_id.values()))
        assert summary["grids"] == 4 and summary["pending"] == 1 and summary["winning"] == 3
        assert summary["staked"] == pytest.approx(4 * 2.20)
        assert summary["won"] == pytest.approx(23.40 + 2.20)
        assert summary["net"] == pytest.approx(23.40 + 2.20 - 4 * 2.20)
        assert summary["unknown_gains"] == 1

    def test_second_loto_draw_of_a_date_is_ignored(self, session):
        self.add_draw_and_prizes(session)
        session.add(FrenchLotoDrawing(date=self.DRAW_DAY, draw_num=2, n1=1, n2=2, n3=4, n4=5, n5=7, lucky=1))
        session.commit()
        add_played_grid(session, FRENCH_LOTO, self.DRAW_DAY, [33, 22, 3, 1, 2], [1])

        [result] = load_results(session)

        assert (result.main_matches, result.rank) == (3, 6)

    def test_euromillions_grid(self, session):
        day = date(2026, 12, 15)
        session.add(EuromillionsDrawing(date=day, n1=43, n2=25, n3=50, n4=19, n5=11, s1=2, s2=6))
        session.add(DrawPrize(game=EUROMILLIONS, draw_date=day, rank=12, amount=5.40))
        session.commit()
        add_played_grid(session, EUROMILLIONS, day, [43, 25, 1, 2, 3], [2, 9])  # 2 + 1

        [result] = load_results(session)

        assert (result.status, result.rank, result.gain, result.stake) == (WON, 12, 5.40, 2.50)

    def test_evaluate_grid_without_draw_is_pending(self):
        grid = {"id": 1, "game": EUROMILLIONS, "draw_date": date(2026, 12, 22),
                "numbers": [1, 2, 3, 4, 5], "bonus": [1, 2], "strategy": None, "stake": 2.5}
        assert evaluate_grid(grid, None, {}).status == PENDING

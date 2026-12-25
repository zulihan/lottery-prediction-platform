"""
Smoke test of the Streamlit app: every tab renders, for both games, without
raising and without showing an error message.

Runs the real app headlessly against the database the app is configured for.
Nothing that saves is clicked.
"""

from datetime import date

import pytest
from sqlalchemy import text
from streamlit.testing.v1 import AppTest

GAMES = {"Euromillions", "French Loto"}
TABS = [
    "Data Overview", "Statistics", "Strategy Generation", "My Grids", "Results Analysis",
    "Visualizations", "Failure Analysis", "Add Latest Draw", "Strategy Performance", "Strategy Lab",
    "Unpopular Grids",
]


def start_app(load_data: bool = True) -> AppTest:
    app = AppTest.from_file("app.py", default_timeout=120).run()
    if load_data:
        for label in ["Load Euromillions Data", "Load French Loto Data"]:
            next(b for b in app.sidebar.button if b.label == label).click()
            app.run()
        assert app.session_state["data_loaded"]
        assert app.session_state["french_loto_data_loaded"]
    return app


def show_other_game_everywhere(app: AppTest) -> None:
    """Every tab has its own game selector: flip them all."""
    for radio in app.radio:
        options = [str(o) for o in radio.options]
        if set(options) == GAMES:
            radio.set_value(next(o for o in options if o != radio.value))
    app.run()


def problems(app: AppTest) -> list:
    """Uncaught exceptions plus the errors the app catches and displays."""
    return [str(e.value) for e in app.exception] + [str(e.value) for e in app.error]


@pytest.mark.integration
@pytest.mark.slow
class TestAppSmoke:
    def test_all_tabs_render_without_data(self):
        app = start_app(load_data=False)
        assert problems(app) == []
        assert [tab.label for tab in app.tabs] == TABS

    def test_all_tabs_render_with_data(self):
        app = start_app()
        assert problems(app) == []

    def test_all_tabs_render_with_the_other_game_selected(self):
        app = start_app()
        show_other_game_everywhere(app)
        assert problems(app) == []

    @pytest.mark.parametrize("visualization", [
        "Number Pairs Heatmap", "Number Frequency Chart", "Hot vs Cold Numbers",
        "Range Distribution", "Star Frequency", "Trends Over Time", "All Visualizations",
    ])
    def test_every_visualization_renders(self, visualization):
        app = start_app()
        next(s for s in app.selectbox if s.label == "Select Visualization Type").set_value(visualization)
        app.run()
        assert problems(app) == []

    def test_generating_combinations_works_for_both_games(self):
        app = start_app()
        next(b for b in app.button if b.label == "Generate Combinations").click()
        app.run()
        assert problems(app) == []
        assert any(s.value == "Generated Combinations" for s in app.subheader)

        show_other_game_everywhere(app)
        next(b for b in app.button if b.key == "loto_quick_generate").click()
        app.run()
        assert problems(app) == []


@pytest.mark.integration
@pytest.mark.slow
class TestMyGrids:
    """The My Grids tab against a temporary database (the other tabs keep the real one)."""

    @pytest.fixture
    def grids_db(self, monkeypatch, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from src.core.database import Base, DrawPrize, FrenchLotoDrawing
        from src.ui import my_grids

        engine = create_engine(f"sqlite:///{tmp_path / 'grids.db'}")
        Base.metadata.create_all(engine)
        make_session = sessionmaker(bind=engine)
        session = make_session()
        session.add(FrenchLotoDrawing(date=date(2026, 12, 16), draw_num=1,
                                      n1=33, n2=22, n3=3, n4=35, n5=37, lucky=6))
        session.add(DrawPrize(game="french_loto", draw_date=date(2026, 12, 16), rank=6, amount=23.40))
        session.commit()
        session.close()
        monkeypatch.setattr(my_grids, "get_session", make_session)
        return make_session

    def fill_and_submit(self, app, numbers, lucky):
        from src.ui.my_grids import NO_PREDICTION

        suffix = f"french_loto_{NO_PREDICTION}"
        next(d for d in app.date_input if d.key == "my_grids_date_french_loto").set_value(date(2026, 12, 16))
        next(m for m in app.multiselect if m.key == f"my_grids_numbers_{suffix}").set_value(numbers)
        next(m for m in app.multiselect if m.key == f"my_grids_bonus_{suffix}").set_value(lucky)
        next(b for b in app.button if b.label == "Add played grid").click()
        app.run()

    def open_tab(self):
        app = start_app(load_data=False)
        next(r for r in app.radio if r.key == "my_grids_game").set_value("French Loto")
        app.run()
        return app

    def test_recorded_grid_shows_its_result_and_can_be_removed(self, grids_db):
        app = self.open_tab()
        assert any("No grid recorded yet" in i.value for i in app.info)

        self.fill_and_submit(app, [33, 22, 3, 1, 2], [1])  # 3 numbers, no lucky: rank 6

        assert problems(app) == []
        table = next(d.value for d in app.dataframe if "Result" in d.value.columns)
        assert table[["Result", "Matches", "Gain (€)"]].values.tolist() == [["Rank 6", "3 + 0", 23.40]]
        metrics = {m.label: m.value for m in app.metric}
        assert metrics["Staked"] == "2.20 €"
        assert metrics["Won"] == "23.40 €"
        assert metrics["Net result"] == "+21.20 €"

        next(b for b in app.button if b.key == "my_grids_remove").click()
        app.run()
        assert problems(app) == []
        assert any("No grid recorded yet" in i.value for i in app.info)

    def test_incomplete_grid_is_refused(self, grids_db):
        app = self.open_tab()

        self.fill_and_submit(app, [33, 22, 3], [1])

        assert any("cannot be recorded" in e.value for e in app.error)
        session = grids_db()
        assert session.execute(text("SELECT COUNT(*) FROM played_grids")).scalar() == 0
        session.close()


@pytest.mark.integration
@pytest.mark.slow
class TestStrategyLab:
    """The Strategy Lab tab: real draws (read only), saved strategies in a temporary database."""

    NAMES = ["Frequency Analysis", "Mixed Strategy"]

    @pytest.fixture
    def lab_db(self, monkeypatch, tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from src.core import strategy_registry
        from src.core.database import Base
        from src.ui import strategy_lab

        engine = create_engine(f"sqlite:///{tmp_path / 'lab.db'}")
        Base.metadata.create_all(engine)
        monkeypatch.setattr(strategy_lab, "get_session", sessionmaker(bind=engine))
        saved = {game: dict(strategies) for game, strategies in strategy_registry._registry.items()}
        yield
        for game, strategies in saved.items():
            strategy_registry._registry[game].clear()
            strategy_registry._registry[game].update(strategies)

    def open_tab(self):
        app = start_app(load_data=False)
        next(r for r in app.radio if r.key == "lab_game").set_value("French Loto")
        app.run()
        next(m for m in app.multiselect if m.key == "lab_components_french_loto").set_value(self.NAMES)
        app.run()
        return app

    def click(self, app, key):
        next(b for b in app.button if b.key == key).click()
        app.run()
        assert problems(app) == []

    def test_overlap_generation_and_backtest(self, lab_db):
        app = self.open_tab()

        self.click(app, "lab_overlap_button_french_loto")
        pairs = next(d.value for d in app.dataframe if "Times chance" in d.value.columns)
        assert len(pairs) == 5

        self.click(app, "lab_generate_french_loto")
        grids = next(d.value for d in app.dataframe if "Lucky" in d.value.columns and "Numbers" in d.value.columns)
        assert len(grids) == 5

        self.click(app, "lab_backtest_button_french_loto")
        results = next(d.value for d in app.dataframe if "Verdict" in d.value.columns)
        assert set(results["Strategy"]) == {*self.NAMES, "Combination", "Random baseline"}

    def test_saved_strategy_is_listed_registered_and_removable(self, lab_db):
        from src.core import strategy_registry

        app = self.open_tab()
        next(t for t in app.text_input if t.key == "lab_name_french_loto").set_value("My blend")
        self.click(app, "lab_save_french_loto")

        saved = next(d.value for d in app.dataframe if "Recipe" in d.value.columns)
        assert saved["Strategy"].tolist() == ["My blend"]
        assert strategy_registry.get("french_loto", "My blend").kind == strategy_registry.COMBINED

        self.click(app, "lab_remove_french_loto")
        assert not any("Recipe" in d.value.columns for d in app.dataframe)
        with pytest.raises(KeyError):
            strategy_registry.get("french_loto", "My blend")

    def test_duplicate_name_is_refused(self, lab_db):
        app = self.open_tab()
        next(t for t in app.text_input if t.key == "lab_name_french_loto").set_value("Frequency Analysis")
        next(b for b in app.button if b.key == "lab_save_french_loto").click()
        app.run()
        assert any("already exists" in e.value for e in app.error)


@pytest.mark.integration
@pytest.mark.slow
class TestUnpopularGrids:
    """The Unpopular Grids tab on the real database (read only)."""

    @pytest.mark.parametrize("game, key, bonus", [
        ("Euromillions", "euromillions", "Stars"), ("French Loto", "french_loto", "Lucky number")])
    def test_popularity_check_and_generation(self, game, key, bonus):
        app = start_app(load_data=False)
        next(r for r in app.radio if r.key == "popularity_game").set_value(game)
        app.run()
        assert problems(app) == []
        check = next(d.value for d in app.dataframe if "Ratio" in d.value.columns)
        # Unpopular draws paid more. The ranks share one prediction, hence the median, not each rank.
        assert check["Ratio"].median() > 1.1

        next(b for b in app.button if b.key == f"popularity_generate_{key}").click()
        app.run()
        assert problems(app) == []
        grids = next(d.value for d in app.dataframe if "Players sharing it" in d.value.columns)
        assert len(grids) == 5 and bonus in grids.columns
        assert grids["Players sharing it"].is_monotonic_increasing
        assert grids["Players sharing it"].iloc[0] < 1

"""
Smoke test of the Streamlit app: every tab renders, for both games, without
raising and without showing an error message.

Runs the real app headlessly against the database the app is configured for.
Nothing that saves is clicked.
"""

import pytest
from streamlit.testing.v1 import AppTest

GAMES = {"Euromillions", "French Loto"}
TABS = [
    "Data Overview", "Statistics", "Strategy Generation", "Results Analysis", "Visualizations",
    "Failure Analysis", "Add Latest Draw", "Strategy Performance",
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

"""Strategy Lab tab: compare strategies, combine them, and test the result against chance."""

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from src.core.database import get_session
from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO
from src.core.strategy_lab import (
    CONSENSUS,
    SAMPLE_SIZE,
    WEIGHTED,
    Combination,
    chance_overlap,
    combined_generator,
    delete_combination,
    list_combinations,
    missing_components,
    overlap_matrix,
    save_combination,
    sync_saved_strategies,
)
from src.core.strategy_registry import COMBINED, all_strategies, get
from src.ui.backtest_view import render_backtest_results, run_comprehensive_backtest
from src.utils.backtesting import evaluate_strategies, load_draws

GAMES = {"Euromillions": EUROMILLIONS, "French Loto": FRENCH_LOTO}
BONUS_LABELS = {EUROMILLIONS: "Stars", FRENCH_LOTO: "Lucky"}
METHOD_LABELS = {
    WEIGHTED: "Weighted average of the strategies",
    CONSENSUS: "Consensus: numbers several strategies agree on",
}
UNSAVED_NAME = "Combination"
GRIDS_SHOWN = 5
# Where the Strategy Performance tab keeps its last backtest, per game
PERFORMANCE_RESULTS = {EUROMILLIONS: "euro_backtest_results", FRENCH_LOTO: "loto_backtest_results"}


def sync_registry():
    """Load the saved strategies into the registry. Called before the tabs are drawn."""
    session = get_session()
    if session is None:
        return
    try:
        sync_saved_strategies(session)
    finally:
        session.close()


def _forget_performance_backtest(game: str):
    """The cached backtest of the Strategy Performance tab no longer matches the strategies."""
    run_comprehensive_backtest.clear()
    st.session_state.pop(PERFORMANCE_RESULTS[game], None)


def render():
    """Render the "Strategy Lab" tab."""
    st.header("🧪 Strategy Lab")
    st.caption(
        "Compare the strategies, combine them into new ones and test the result against chance. "
        "Draws are independent: expect a combination to score like random picks, and check it here."
    )
    game = GAMES[st.radio("Select Lottery Type", list(GAMES), horizontal=True, key="lab_game")]

    session = get_session()
    if session is None:
        st.error("Could not connect to database.")
        return
    try:
        _render_overlap(game)
        _render_combination(session, game)
        _render_saved(session, game)
    finally:
        session.close()


def _render_overlap(game: str):
    st.subheader("How different are the strategies?")
    state_key = f"lab_overlap_{game}"
    if st.button("Measure overlap", key=f"lab_overlap_button_{game}"):
        with st.spinner("Generating grids with every strategy..."):
            data = load_draws(game)
            st.session_state[state_key] = (overlap_matrix(game, data), chance_overlap(game, data))
    if state_key not in st.session_state:
        st.caption("Generates 50 grids per strategy from the whole history and counts the numbers "
                   "two strategies have in common.")
        return

    overlap, chance = st.session_state[state_key]
    figure = px.imshow(overlap, text_auto=".2f", aspect="auto", zmin=0,
                       color_continuous_scale="Blues", height=480,
                       labels={"color": "Shared numbers"})
    st.plotly_chart(figure, use_container_width=True)
    st.caption(
        f"Average count of numbers shared by a grid of the row strategy and a grid of the column "
        f"strategy. Two unrelated grids share {chance:.2f} numbers: values close to it mean the "
        f"two strategies pick as differently as random grids do. The diagonal compares a strategy "
        f"with itself: a high value means it keeps coming back to the same numbers, or the same grids."
    )

    names = list(overlap.index)
    pairs = [
        {"Strategy A": first, "Strategy B": second, "Shared numbers": overlap.loc[first, second],
         "Times chance": overlap.loc[first, second] / chance}
        for i, first in enumerate(names) for second in names[i + 1:]
        if not np.isnan(overlap.loc[first, second])
    ]
    if pairs:
        closest = pd.DataFrame(pairs).sort_values("Shared numbers", ascending=False).head(5)
        st.markdown("**Most similar pairs**")
        st.dataframe(
            closest.style.format({"Shared numbers": "{:.2f}", "Times chance": "{:.1f}x"}),
            use_container_width=True, hide_index=True)


def _combination_from_widgets(game: str):
    """Read the combination being built. Returns None until it is valid."""
    candidates = [s.name for s in all_strategies(game) if s.kind != COMBINED]
    names = st.multiselect("Strategies to combine", candidates, key=f"lab_components_{game}",
                           help=f"Each strategy is asked for {SAMPLE_SIZE} grids; how often it picks "
                                f"a number is read as its opinion of that number.")
    method = st.radio("How to combine", list(METHOD_LABELS), format_func=METHOD_LABELS.get,
                      key=f"lab_method_{game}")
    if len(names) < 2:
        st.info("Pick at least two strategies.")
        return None

    weights = {name: 1.0 for name in names}
    min_votes = min(2, len(names))
    if method == WEIGHTED:
        for column, name in zip(st.columns(len(names)), names):
            weights[name] = column.number_input(
                f"Weight: {name}", min_value=0.1, max_value=10.0, value=1.0, step=0.5,
                key=f"lab_weight_{game}_{name}")
    else:
        min_votes = st.slider(
            "Votes needed to keep a number", 1, len(names), min_votes, key=f"lab_votes_{game}",
            help="A strategy votes for the numbers it picks more often than chance would.")
    focus = st.slider(
        "Focus", 1.0, 5.0, 2.0, 0.5, key=f"lab_focus_{game}",
        help="1 follows the combined scores; higher values concentrate the grids on the best-rated numbers.")
    return Combination(components=tuple((name, weights[name]) for name in names),
                       method=method, min_votes=min_votes, focus=focus)


def _render_combination(session, game: str):
    st.subheader("Combine strategies")
    combination = _combination_from_widgets(game)
    if combination is None:
        return
    st.caption(combination.describe())

    grids_key, backtest_key = f"lab_grids_{game}", f"lab_backtest_{game}"
    left, right = st.columns(2)
    if left.button("Generate grids", key=f"lab_generate_{game}"):
        with st.spinner("Generating..."):
            grids = combined_generator(game, combination)(load_draws(game), GRIDS_SHOWN)
        st.session_state[grids_key] = (combination, grids)
    if right.button("Backtest against chance", type="primary", key=f"lab_backtest_button_{game}"):
        with st.spinner("Running walk-forward backtest... This may take a minute..."):
            strategies = [get(game, name) for name, _ in combination.components]
            strategies.append((UNSAVED_NAME, combined_generator(game, combination)))
            results = evaluate_strategies(load_draws(game), game, refit_every=10, strategies=strategies)
        st.session_state[backtest_key] = (combination, results)

    # Results are only shown for the combination currently on screen.
    if st.session_state.get(grids_key, (None,))[0] == combination:
        st.dataframe(pd.DataFrame([
            {"Numbers": " - ".join(map(str, numbers)), BONUS_LABELS[game]: " - ".join(map(str, bonus))}
            for numbers, bonus in st.session_state[grids_key][1]
        ]), use_container_width=True, hide_index=True)
        if len(st.session_state[grids_key][1]) < GRIDS_SHOWN:
            st.caption("These scores leave fewer distinct grids than asked. A lower focus, fewer "
                       "votes needed or other strategies give more variety.")
    if st.session_state.get(backtest_key, (None,))[0] == combination:
        st.markdown(f"**'{UNSAVED_NAME}' next to the strategies it is made of**")
        render_backtest_results(st.session_state[backtest_key][1], BONUS_LABELS[game], compact=True)
        st.caption("Figures are comparable within this table only: the Strategy Performance tab "
                   "plays another number of grids per draw.")

    name = st.text_input("Name of the new strategy", key=f"lab_name_{game}", max_chars=100)
    if st.button("Save strategy", key=f"lab_save_{game}"):
        try:
            save_combination(session, game, name, combination)
            _forget_performance_backtest(game)
            st.success(f"'{name.strip()}' saved: it will be tested with the others the next time "
                       f"you run the Strategy Performance backtest.")
        except ValueError as exc:
            st.error(f"This strategy cannot be saved: {exc}")


def _render_saved(session, game: str):
    saved = list_combinations(session, game)
    if not saved:
        return
    st.subheader("Saved strategies")
    rows = []
    for name, combination in saved:
        if combination is None:
            rows.append({"Strategy": name, "Recipe": "⚠️ Unreadable recipe: remove it", "Focus": None})
            continue
        missing = missing_components(game, combination)
        warning = f" ⚠️ Not usable: {', '.join(missing)} no longer exists" if missing else ""
        rows.append({"Strategy": name, "Recipe": combination.describe() + warning,
                     "Focus": combination.focus})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    with st.expander("Remove a saved strategy"):
        st.selectbox("Strategy to remove", [name for name, _ in saved], key=f"lab_remove_choice_{game}")
        st.button("Remove this strategy", key=f"lab_remove_{game}", on_click=_remove_saved, args=(game,))


def _remove_saved(game: str):
    """Button callback: runs before the page is drawn again, so the list is already up to date."""
    name = st.session_state.pop(f"lab_remove_choice_{game}", None)
    session = get_session()
    if name is None or session is None:
        return
    try:
        delete_combination(session, game, name)
        _forget_performance_backtest(game)
    finally:
        session.close()

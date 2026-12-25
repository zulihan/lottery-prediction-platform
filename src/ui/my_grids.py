"""My Grids tab: the grids actually played and what they won."""

import json
from datetime import date

import pandas as pd
import streamlit as st

from src.core.database import FrenchLotoPrediction, GeneratedCombination, get_session
from src.core.game_rules import (
    EUROMILLIONS,
    FRENCH_LOTO,
    expected_draw_dates,
    next_draw_date,
    rules_for,
)
from src.core.played_grids import (
    LOST,
    PENDING,
    WON,
    add_played_grid,
    delete_played_grid,
    load_results,
    summarize,
)
from src.core.prizes import DEFAULT_STAKE
from src.utils.backtesting import chance_expectation

GAMES = {"Euromillions": EUROMILLIONS, "French Loto": FRENCH_LOTO}
GAME_LABELS = {code: label for label, code in GAMES.items()}
BONUS_LABELS = {EUROMILLIONS: "Stars", FRENCH_LOTO: "Lucky number"}
NO_PREDICTION = "Enter the numbers myself"


def render():
    """Render the "My Grids" tab."""
    st.header("🎟️ My Grids")
    st.caption(
        "Record the grids you actually play. Results and winnings are computed from the "
        "official draws and prize amounts, once the draw is in the database."
    )

    session = get_session()
    if session is None:
        st.error("Could not connect to database.")
        return
    try:
        _render_add_form(session)
        results = load_results(session)
        if not results:
            st.info("No grid recorded yet. Add the first one above.")
            return
        _render_summary(results)
        _render_grids(session, results)
    finally:
        session.close()


def _saved_predictions(session, game: str) -> list:
    """Latest saved predictions of a game as (label, numbers, bonus, strategy)."""
    predictions = []
    model = GeneratedCombination if game == EUROMILLIONS else FrenchLotoPrediction
    parsed = []
    for row in session.query(model).order_by(model.id.desc()).limit(20).all():
        try:
            if game == EUROMILLIONS:
                parsed.append((row.id, json.loads(row.numbers), json.loads(row.stars), row.strategy))
            else:
                parsed.append((row.id, [int(n) for n in row.numbers.split("-")], [row.lucky], row.strategy))
        except (ValueError, TypeError):
            continue  # a malformed saved prediction must not hide the others
    for prediction_id, numbers, bonus, strategy in parsed:
        label = (f"#{prediction_id}: {' - '.join(map(str, numbers))} + {' - '.join(map(str, bonus))}"
                 + (f" ({strategy})" if strategy else ""))
        predictions.append((label, numbers, bonus, strategy))
    return predictions


def _render_add_form(session):
    st.subheader("Add a played grid")
    game_label = st.radio("Select Lottery Type", list(GAMES), horizontal=True, key="my_grids_game")
    game = GAMES[game_label]
    today = date.today()
    rules = rules_for(game, today)

    predictions = {label: (numbers, bonus, strategy)
                   for label, numbers, bonus, strategy in _saved_predictions(session, game)}
    source = st.selectbox(
        "Start from", [NO_PREDICTION] + list(predictions), key=f"my_grids_source_{game}",
        help="Saved predictions come from the Save buttons of the Strategy Generation tab.",
    )
    numbers_default, bonus_default, strategy_default = predictions.get(source, ([], [], ""))

    # Keys depend on the source so that picking a prediction refreshes the defaults.
    suffix = f"{game}_{source}"
    with st.form(f"my_grids_form_{game}"):
        left, right = st.columns(2)
        with left:
            draw_date = st.date_input("Draw date", value=next_draw_date(game, today),
                                      key=f"my_grids_date_{game}")
            numbers = st.multiselect(
                f"Numbers ({rules.main_count} out of 1-{rules.main_max})",
                list(range(1, rules.main_max + 1)), default=numbers_default,
                max_selections=rules.main_count, key=f"my_grids_numbers_{suffix}")
            bonus = st.multiselect(
                f"{BONUS_LABELS[game]} ({rules.bonus_count} out of 1-{rules.bonus_max})",
                list(range(1, rules.bonus_max + 1)), default=bonus_default,
                max_selections=rules.bonus_count, key=f"my_grids_bonus_{suffix}")
        with right:
            strategy = st.text_input("Strategy (optional)", value=strategy_default or "",
                                     key=f"my_grids_strategy_{suffix}")
            stake = st.number_input("Stake (€)", min_value=0.10, value=DEFAULT_STAKE[game], step=0.10,
                                    format="%.2f", key=f"my_grids_stake_{game}",
                                    help="Price of a simple grid without options.")
        submitted = st.form_submit_button("Add played grid", type="primary")

    if submitted:
        try:
            add_played_grid(session, game, draw_date, numbers, bonus, strategy=strategy, stake=stake)
            st.success(f"Grid recorded for the {game_label} draw of {draw_date}.")
            if draw_date not in expected_draw_dates(game, draw_date, draw_date):
                st.warning(f"{draw_date:%A %d/%m/%Y} is not a regular {game_label} draw day: "
                           f"unless it is a special draw, this grid will never get a result.")
        except ValueError as exc:
            st.error(f"This grid cannot be recorded: {exc}")


def _render_summary(results):
    summary = summarize(results)
    st.subheader("Results")
    columns = st.columns(4)
    columns[0].metric("Grids with a result", summary["grids"],
                      help=f"{summary['pending']} more waiting for their draw.")
    columns[1].metric("Staked", f"{summary['staked']:.2f} €")
    columns[2].metric("Won", f"{summary['won']:.2f} €")
    columns[3].metric("Net result", f"{summary['net']:+.2f} €")

    settled = [r for r in results if r.status != PENDING]
    if settled:
        by_chance = sum(chance_expectation(r.game, r.draw_date).win for r in settled) / len(settled)
        st.caption(
            f"{summary['winning']} winning grid(s) out of {summary['grids']} "
            f"({summary['winning'] / summary['grids']:.0%}). Random grids win a prize "
            f"{by_chance:.0%} of the time, the smallest ones included."
        )
    if summary["unknown_gains"]:
        st.warning(f"{summary['unknown_gains']} winning grid(s) have no prize amount yet: "
                   f"update the draws from the sidebar.")


def _result_text(result) -> str:
    if result.status == PENDING:
        if result.draw_date < date.today():
            return "Draw not in the database"
        return "⏳ Waiting for the draw"
    if result.status == LOST:
        return "No win"
    return f"Rank {result.rank}"


def _render_grids(session, results):
    table = pd.DataFrame([{
        "Draw date": r.draw_date,
        "Game": GAME_LABELS[r.game],
        "Numbers": " - ".join(map(str, r.numbers)),
        "Bonus": " - ".join(map(str, r.bonus)),
        "Strategy": r.strategy or "",
        "Result": _result_text(r),
        "Matches": "" if r.status == PENDING else f"{r.main_matches} + {r.bonus_matches}",
        "Stake (€)": r.stake,
        "Gain (€)": r.gain,
    } for r in results])
    st.dataframe(
        table.style.format({"Stake (€)": "{:.2f}", "Gain (€)": "{:.2f}"}, na_rep="-"),
        use_container_width=True, hide_index=True)

    settled = [r for r in results if r.status != PENDING]
    if len({r.strategy for r in settled}) > 1:
        st.subheader("By strategy")
        per_strategy = pd.DataFrame([{
            "Strategy": r.strategy or "(none)", "Grids": 1, "Winning": int(r.status == WON),
            "Staked (€)": r.stake, "Won (€)": r.gain or 0.0,
        } for r in settled]).groupby("Strategy", as_index=False).sum()
        per_strategy["Net (€)"] = per_strategy["Won (€)"] - per_strategy["Staked (€)"]
        st.dataframe(
            per_strategy.style.format({"Staked (€)": "{:.2f}", "Won (€)": "{:.2f}", "Net (€)": "{:+.2f}"}),
            use_container_width=True, hide_index=True)
        st.caption("With a handful of grids these gaps are luck: see the Strategy Performance tab. "
                   "Winning grids without a prize amount yet count as 0 €.")

    with st.expander("Remove a grid"):
        labels = {
            f"#{r.grid_id}: {GAME_LABELS[r.game]} {r.draw_date}: "
            f"{' - '.join(map(str, r.numbers))} + {' - '.join(map(str, r.bonus))}": r.grid_id
            for r in results
        }
        choice = st.selectbox("Grid to remove", list(labels), key="my_grids_remove_choice")
        if st.button("Remove this grid", key="my_grids_remove"):
            delete_played_grid(session, labels[choice])
            st.rerun()

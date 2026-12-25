"""Unpopular Grids tab: which numbers players pick, and grids few of them share."""

import logging
import random

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from src.core.game_rules import EUROMILLIONS, FRENCH_LOTO
from src.core.popularity import (
    BIRTHDAY_LIMIT,
    estimate_popularity,
    least_popular,
    load_prizes,
    prizes_fingerprint,
    verify_payouts,
)
from src.core.strategy_registry import all_strategies, get
from src.utils.backtesting import load_draws, random_generator

GAMES = {"Euromillions": EUROMILLIONS, "French Loto": FRENCH_LOTO}
BONUS_LABELS = {EUROMILLIONS: "Stars", FRENCH_LOTO: "Lucky number"}
RANDOM_GRIDS = "Random grids"

logger = logging.getLogger(__name__)


@st.cache_data(max_entries=4, show_spinner=False)
def _analysis(game: str, fingerprint: tuple):
    """Popularity estimate and its check on held-out draws, from the database.

    `fingerprint` only keys the cache: the analysis is redone after an import of draws.
    """
    draws, prizes = load_draws(game), load_prizes(game)
    return estimate_popularity(game, draws, prizes), verify_payouts(game, draws, prizes)


def render():
    """Render the "Unpopular Grids" tab."""
    st.header("🙈 Unpopular Grids")
    st.caption(
        "No grid is more likely to win than another, but prizes are shared between winners: "
        "a grid few players pick pays more when it wins. Popularity is read from the official "
        "number of winners per rank of every draw."
    )
    game = GAMES[st.radio("Select Lottery Type", list(GAMES), horizontal=True, key="popularity_game")]
    try:
        popularity, verification = _analysis(game, prizes_fingerprint(game))
    except Exception as exc:  # no prize data yet, database created before prizes were imported, ...
        logger.warning("Popularity of %s not estimated: %s", game, exc)
        st.info(f"Popularity cannot be estimated yet ({exc}). Update the draws from the sidebar.")
        return

    _render_numbers(game, popularity)
    _render_verification(verification)
    _render_generator(game, popularity)


def _ranking(values: np.ndarray, count: int, most: bool) -> str:
    order = np.argsort(-values if most else values)[:count]
    return ", ".join(f"{int(i) + 1} (x{values[i]:.2f})" for i in order)


def _render_numbers(game: str, popularity):
    st.subheader("Which numbers do players pick?")
    for label, values in (("Number", popularity.main), (BONUS_LABELS[game], popularity.bonus)):
        chart = pd.DataFrame({label: np.arange(1, len(values) + 1), "Popularity": values})
        figure = px.bar(chart, x=label, y="Popularity", color="Popularity", height=280,
                        color_continuous_scale="RdBu_r", color_continuous_midpoint=1.0)
        figure.add_hline(y=1.0, line_dash="dash", annotation_text="average")
        figure.update_layout(coloraxis_showscale=False, margin=dict(t=20, b=20))
        st.plotly_chart(figure, use_container_width=True, key=f"popularity_chart_{game}_{label}")
    st.markdown(
        f"- **Most played numbers**: {_ranking(popularity.main, 5, most=True)}\n"
        f"- **Least played numbers**: {_ranking(popularity.main, 5, most=False)}\n"
        f"- **{BONUS_LABELS[game]}**: most played {_ranking(popularity.bonus, 2, most=True)}, "
        f"least played {_ranking(popularity.bonus, 2, most=False)}\n"
        f"- **Two consecutive numbers** in a grid: x{popularity.consecutive:.2f} players "
        f"(they tend to be avoided)\n"
        f"- **Every number up to {BIRTHDAY_LIMIT}** (birthday grids): x{popularity.birthday:.2f} players"
    )
    st.caption(
        f"1.00 is an average number; x1.30 means about 30% more players than average pick it. "
        f"Estimated from {popularity.draws} draws ({popularity.first_draw:%d/%m/%Y} to "
        f"{popularity.last_draw:%d/%m/%Y}). These are estimates: gaps of a few hundredths between "
        f"two numbers are within the margin of error, so the rankings are not strict."
        + (" Euromillions winners are counted across all the countries playing, so this is the "
           "taste of European players as a whole." if game == EUROMILLIONS else "")
    )


def _render_verification(verification: pd.DataFrame):
    st.subheader("Did unpopular draws really pay more?")
    if verification.empty:
        st.info("Not enough recent draws to check.")
        return
    table = verification.rename(columns={
        "rank": "Rank", "matches": "Matches", "draws": "Draws",
        "unpopular_median": "Unpopular numbers drawn (€)",
        "popular_median": "Popular numbers drawn (€)", "ratio": "Ratio"})
    st.dataframe(
        table.style.format({"Unpopular numbers drawn (€)": "{:.2f}",
                            "Popular numbers drawn (€)": "{:.2f}", "Ratio": "x{:.2f}"}),
        use_container_width=True, hide_index=True)
    st.caption(
        f"Check on draws the estimate has not seen: popularity is estimated on the oldest 70% of "
        f"the draws, and the latest {int(verification['draws'].max())} are split in three by the "
        f"predicted popularity of what was drawn. The table compares the median amount paid per "
        f"winner in the least and in the most popular third."
    )


def _render_generator(game: str, popularity):
    st.subheader("Grids few players share")
    left, middle, right = st.columns(3)
    source = left.selectbox(
        "Grids proposed by", [RANDOM_GRIDS] + [s.name for s in all_strategies(game)],
        key=f"popularity_source_{game}",
        help="The strategy proposes candidates; the least shared ones are kept.")
    count = middle.slider("Number of grids", 1, 10, 5, key=f"popularity_count_{game}")
    pool = right.slider("Candidates per grid", 5, 50, 20, 5, key=f"popularity_pool_{game}",
                        help="More candidates give less shared grids, further from what the strategy "
                             "proposes first.")

    state_key = f"popularity_grids_{game}"
    if st.button("Generate", type="primary", key=f"popularity_generate_{game}"):
        generate = (random_generator(game, random.Random()) if source == RANDOM_GRIDS
                    else get(game, source).generate)
        try:
            with st.spinner("Generating candidates..."):
                candidates = generate(load_draws(game), count * pool)
        except Exception as exc:  # a strategy failing must not break the tab
            st.error(f"{source} could not generate grids: {exc}")
            return
        if not candidates:
            st.error(f"{source} returned no grid.")
            return
        typical = float(np.median([popularity.index(*grid) for grid in candidates]))
        st.session_state[state_key] = (least_popular(candidates, popularity, count), typical, source)

    if state_key not in st.session_state:
        return
    kept, typical, kept_source = st.session_state[state_key]
    st.dataframe(pd.DataFrame([{
        "Numbers": " - ".join(map(str, numbers)),
        BONUS_LABELS[game]: " - ".join(map(str, bonus)),
        "Players sharing it": index,
    } for (numbers, bonus), index in kept]).style.format({"Players sharing it": "about x{:.1f}"}),
        use_container_width=True, hide_index=True)
    st.caption(
        f"'Players sharing it' is an estimate compared with a grid of average numbers: x0.5 means "
        f"roughly half as many players hold this exact grid. Keeping the lowest of many candidates "
        f"also keeps the luckiest estimates, so read these figures as optimistic. A typical grid "
        f"proposed by {kept_source} was at about x{typical:.1f}. "
        f"The chance of winning is unchanged, and the estimate only sees numbers and the two "
        f"patterns above: it cannot tell grids drawn as a shape on the play slip or copied from a "
        f"past draw, which are popular too."
    )

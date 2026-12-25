"""Walk-forward backtest: cached run and shared rendering."""

import logging
import pandas as pd
import streamlit as st
import plotly.express as px

from src.utils.backtesting import quick_backtest, RANDOM_BASELINE, BETTER

logger = logging.getLogger(__name__)


@st.cache_data(ttl=3600, show_spinner=False)  # Cache for 1 hour
def run_comprehensive_backtest(lottery_type: str, num_predictions: int = 20, _cache_version: int = 3):
    """
    Run the walk-forward backtest of all strategies against chance.

    Cached to avoid re-running on every page load.
    Results cached for 1 hour (3600 seconds).

    Args:
        lottery_type: "euromillions" or "french_loto"
        num_predictions: Grids played per test draw
        _cache_version: Internal version for cache invalidation (increment to force refresh)

    Returns:
        DataFrame with performance metrics
    """
    try:
        logger.info(f"Running backtest for {lottery_type}...")
        results = quick_backtest(lottery_type, num_predictions)
        return results
    except Exception as e:
        logger.error(f"Backtest failed: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        return None


def render_backtest_results(results, bonus_label: str, compact: bool = False):
    """Show walk-forward backtest results next to what pure chance gives."""
    failed = results[results['error'].notna()]
    scored = results[results['error'].isna()]
    strategies_scored = scored[scored['strategy'] != RANDOM_BASELINE]

    def show_failures():
        if len(failed) > 0:
            with st.expander(f"⚠️ {len(failed)} Strategy Errors", expanded=len(strategies_scored) == 0):
                for _, row in failed.iterrows():
                    st.error(f"**{row['strategy']}**: {row['error']}")

    if len(strategies_scored) == 0 or 'verdict' not in scored.columns:
        st.error("Backtest failed for every strategy. Please check your data.")
        show_failures()
        return

    reference = scored.iloc[0]
    draws, grids = int(reference['total_tests']), int(reference['total_predictions'])
    winners = strategies_scored[strategies_scored['verdict'] == BETTER]
    if len(winners) == 0:
        st.info(
            f"**No strategy beats chance.** Over the last {draws} draws ({grids} grids per strategy), "
            f"none of the {len(strategies_scored)} strategies tested scores better than random picks."
        )
    else:
        st.success(
            f"**{', '.join(winners['strategy'])}** scored above chance over the last {draws} draws, "
            f"even after correcting for the number of strategies compared. Treat it with caution: "
            f"draws are independent, so this is expected to fade."
        )

    table = scored[['strategy', 'avg_number_score', 'avg_bonus_score', 'avg_score', 'edge',
                    'win_rate', 'p_adjusted', 'verdict']].rename(columns={
        'strategy': 'Strategy', 'avg_number_score': 'Nums /5', 'avg_bonus_score': bonus_label,
        'avg_score': 'Total', 'edge': 'Gap to chance', 'win_rate': 'Win %',
        'p_adjusted': 'p (adjusted)', 'verdict': 'Verdict'})
    # Streamlit shows a missing number as "None" whatever the Styler says: the
    # random baseline is not part of the correction, so give it a dash.
    table['p (adjusted)'] = table['p (adjusted)'].map(
        lambda p: '-' if pd.isna(p) else f'{p:.2f}')
    st.dataframe(
        table.style.format({'Nums /5': '{:.3f}', bonus_label: '{:.3f}', 'Total': '{:.3f}',
                            'Gap to chance': '{:+.3f}', 'Win %': '{:.1f}'}, na_rep='-'),
        use_container_width=True, hide_index=True)
    st.caption(
        f"Chance gives {reference['expected_number_score']:.3f} numbers and "
        f"{reference['expected_bonus_score']:.3f} {bonus_label.lower()} per grid "
        f"(total {reference['expected_score']:.3f}), and wins a prize "
        f"{reference['expected_win_rate']:.1f}% of the time. Walk-forward: each strategy only sees "
        f"the draws before the one it is scored on. p (adjusted) below 0.05 would mean a real "
        f"difference from chance, but about one backtest in twenty raises such a flag by luck alone. "
        f"'{RANDOM_BASELINE}' is a control playing random grids."
    )

    if not compact:
        fig = px.bar(scored, x='strategy', y='edge', height=320,
                     labels={'strategy': 'Strategy', 'edge': 'Gap to chance (matches per grid)'})
        fig.add_hline(y=0, line_dash='dash', annotation_text='chance')
        st.plotly_chart(fig, use_container_width=True)

    show_failures()

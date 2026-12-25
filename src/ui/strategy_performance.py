"""Strategy Performance tab."""

import streamlit as st
import pandas as pd
import plotly.express as px

from src.core.database import get_db_connection
from src.ui.backtest_view import run_comprehensive_backtest, render_backtest_results


def render():
    """Render the "Strategy Performance" tab."""
    st.header("Strategy Performance Analysis")

    # Select lottery type for the performance analysis
    lottery_perf_type = st.radio(
        "Select Lottery Type",
        ["Euromillions", "French Loto"],
        horizontal=True,
        key="perf_lottery_type"
    )
    if lottery_perf_type == "French Loto":
        _render_french_loto()
    else:
        _render_euromillions()


def _render_french_loto():
    """Strategy Performance for French Loto."""
    st.subheader("French Loto Strategy Performance")

    st.markdown("""
    **Walk-forward backtest**: each strategy is scored on the latest draws using only the draws
    that came before, then compared with what pure chance gives (cached for 1 hour).
    """)

    # Backtest configuration
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        num_preds = st.number_input(
            "Grids per draw",
            min_value=5,
            max_value=50,
            value=20,
            key="loto_backtest_num_preds"
        )
    with col2:
        st.write("")
        st.write("")
        run_backtest_btn = st.button("🔄 Run Backtest", type="primary", key="run_loto_backtest")
    with col3:
        st.write("")
        st.write("")
        if st.button("🗑️ Clear Cache", key="clear_loto_cache", help="Clear cached results and force fresh backtest"):
            st.cache_data.clear()
            st.success("Cache cleared!")

    # Run backtest
    if run_backtest_btn or 'loto_backtest_results' in st.session_state:
        with st.spinner("Running walk-forward backtest... This may take a minute..."):
            backtest_results = run_comprehensive_backtest("french_loto", num_preds)
        if backtest_results is not None and len(backtest_results) > 0:
            st.session_state.loto_backtest_results = backtest_results
            render_backtest_results(backtest_results, "Lucky")
        else:
            st.error("Backtest failed. Please check database connection and ensure you have sufficient historical data.")
    else:
        st.info("👆 Click 'Run Backtest' to compare the strategies with chance on your database data.")

    # Separate Lucky Number Strategies Section
    st.divider()
    st.subheader("🍀 Lucky Number Strategies (Separate Analysis)")
    st.markdown("""
    **Analyze lucky number strategies independently** from main number strategies.
    This helps identify the best approach specifically for the lucky number (1-10).
    """)

    col1, col2 = st.columns([2, 1])
    with col1:
        run_lucky_backtest = st.button("🔄 Run Lucky Number Backtest", type="primary", key="run_lucky_backtest")
    with col2:
        generate_lucky = st.button("🎲 Generate Lucky Number", key="generate_lucky_btn")

    if run_lucky_backtest:
        with st.spinner("Running lucky number backtest..."):
            try:
                from src.core.lucky_number_strategies import LuckyNumberStrategies, backtest_lucky_strategies

                conn = get_db_connection()
                if conn:
                    loto_data = pd.read_sql("SELECT * FROM french_loto_drawings ORDER BY date", conn)

                    if not loto_data.empty:
                        results = backtest_lucky_strategies(loto_data, test_size=0.3)

                        st.markdown("### Lucky Number Strategy Performance")

                        results_df = pd.DataFrame([
                            {
                                'Strategy': strategy,
                                'Predictions': data['predictions'],
                                'Matches': data['matches'],
                                'Win Rate (%)': data['win_rate'],
                                'Expected Random (%)': data['expected_random']
                            }
                            for strategy, data in results.items()
                        ])
                        results_df = results_df.sort_values('Win Rate (%)', ascending=False)

                        best = results_df.iloc[0]
                        st.success(f"🏆 **Best Lucky Strategy: {best['Strategy']}** with {best['Win Rate (%)']}% win rate")

                        fig = px.bar(results_df, x='Strategy', y='Win Rate (%)',
                                   color='Win Rate (%)', color_continuous_scale='Greens',
                                   title='Lucky Number Strategy Win Rates')
                        fig.add_hline(y=10, line_dash="dash", line_color="red",
                                    annotation_text="Random (10%)")
                        st.plotly_chart(fig, use_container_width=True)

                        st.dataframe(results_df, use_container_width=True)
                        st.info("**Note**: Random probability is 10% (1/10). Strategies above this line perform better than random.")
                    else:
                        st.error("No data available for backtesting.")
            except Exception as e:
                st.error(f"Error running lucky backtest: {str(e)}")

    if generate_lucky:
        with st.spinner("Generating lucky number..."):
            try:
                from src.core.lucky_number_strategies import LuckyNumberStrategies

                conn = get_db_connection()
                if conn:
                    loto_data = pd.read_sql("SELECT * FROM french_loto_drawings ORDER BY date", conn)

                    if not loto_data.empty:
                        strategies = LuckyNumberStrategies(loto_data)

                        st.markdown("### Generated Lucky Numbers by Strategy")

                        strategy_names = ['frequency', 'balanced', 'contrarian', 'time_series', 
                                        'hot_cold', 'range_balanced', 'weighted_random']

                        cols = st.columns(len(strategy_names))
                        for i, strat in enumerate(strategy_names):
                            with cols[i]:
                                result = strategies.generate(strat)
                                st.metric(
                                    label=strat.replace('_', ' ').title(),
                                    value=result['lucky_number'],
                                    delta=f"Score: {result['score']:.0f}"
                                )

                        stats = strategies.get_statistics()
                        with st.expander("📊 Lucky Number Statistics"):
                            st.write("**Most Frequent:**", [f"{n}: {f} times" for n, f in stats['most_frequent']])
                            st.write("**Least Frequent:**", [f"{n}: {f} times" for n, f in stats['least_frequent']])
            except Exception as e:
                st.error(f"Error generating lucky numbers: {str(e)}")


def _render_euromillions():
    """Strategy Performance for Euromillions."""
    st.subheader("Euromillions Strategy Performance (Main Numbers)")

    st.markdown("""
    **Walk-forward backtest**: each strategy is scored on the latest draws using only the draws
    that came before, then compared with what pure chance gives (cached for 1 hour).
    """)

    # Backtest configuration
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        num_preds_euro = st.number_input(
            "Grids per draw",
            min_value=5,
            max_value=50,
            value=20,
            key="euro_backtest_num_preds"
        )
    with col2:
        st.write("")
        st.write("")
        run_backtest_euro_btn = st.button("🔄 Run Backtest", type="primary", key="run_euro_backtest")
    with col3:
        st.write("")
        st.write("")
        if st.button("🗑️ Clear Cache", key="clear_euro_cache", help="Clear cached results and force fresh backtest"):
            st.cache_data.clear()
            st.success("Cache cleared!")

    # Run backtest
    if run_backtest_euro_btn or 'euro_backtest_results' in st.session_state:
        with st.spinner("Running walk-forward backtest... This may take a minute..."):
            backtest_results = run_comprehensive_backtest("euromillions", num_preds_euro)
        if backtest_results is not None and len(backtest_results) > 0:
            st.session_state.euro_backtest_results = backtest_results
            render_backtest_results(backtest_results, "Stars")
        else:
            st.error("Backtest failed. Please check database connection and ensure you have sufficient historical data.")
    else:
        st.info("👆 Click 'Run Backtest' to compare the strategies with chance on your database data.")

    # Separate Star Strategies Section
    st.divider()
    st.subheader("⭐ Star Strategies (Separate Analysis)")
    st.markdown("""
    **Analyze star strategies independently** from main number strategies.
    This helps identify the best approach specifically for the stars (1-12).
    """)

    col1, col2 = st.columns([2, 1])
    with col1:
        run_star_backtest = st.button("🔄 Run Star Backtest", type="primary", key="run_star_backtest")
    with col2:
        generate_stars = st.button("🎲 Generate Stars", key="generate_stars_btn")

    if run_star_backtest:
        with st.spinner("Running star backtest..."):
            try:
                from src.core.lucky_number_strategies import StarStrategies, backtest_star_strategies

                conn = get_db_connection()
                if conn:
                    euro_data = pd.read_sql("SELECT * FROM euromillions_drawings ORDER BY date", conn)

                    if not euro_data.empty:
                        results = backtest_star_strategies(euro_data, test_size=0.3)

                        st.markdown("### Star Strategy Performance")

                        results_df = pd.DataFrame([
                            {
                                'Strategy': strategy,
                                'Predictions': data['predictions'],
                                'Full Matches (2/2)': data['full_matches'],
                                'Partial (1/2)': data['partial_matches'],
                                'Full Match Rate (%)': data['full_match_rate'],
                                'Partial Rate (%)': data['partial_match_rate'],
                                'Expected Random (%)': data['expected_random_full']
                            }
                            for strategy, data in results.items()
                        ])
                        results_df = results_df.sort_values('Full Match Rate (%)', ascending=False)

                        best = results_df.iloc[0]
                        st.success(f"🏆 **Best Star Strategy: {best['Strategy']}** with {best['Full Match Rate (%)']}% full match rate")

                        col1, col2 = st.columns(2)
                        with col1:
                            fig = px.bar(results_df, x='Strategy', y='Full Match Rate (%)',
                                       color='Full Match Rate (%)', color_continuous_scale='Blues',
                                       title='Full Star Match Rates (2/2)')
                            fig.add_hline(y=1.52, line_dash="dash", line_color="red",
                                        annotation_text="Random (1.52%)")
                            st.plotly_chart(fig, use_container_width=True)

                        with col2:
                            fig = px.bar(results_df, x='Strategy', y='Partial Rate (%)',
                                       color='Partial Rate (%)', color_continuous_scale='Oranges',
                                       title='Partial Match Rates (1/2)')
                            st.plotly_chart(fig, use_container_width=True)

                        st.dataframe(results_df, use_container_width=True)
                        st.info("**Note**: Random probability for 2/2 stars is 1.52% (1/66). Strategies above this perform better than random.")
                    else:
                        st.error("No data available for backtesting.")
            except Exception as e:
                st.error(f"Error running star backtest: {str(e)}")

    if generate_stars:
        with st.spinner("Generating stars..."):
            try:
                from src.core.lucky_number_strategies import StarStrategies

                conn = get_db_connection()
                if conn:
                    euro_data = pd.read_sql("SELECT * FROM euromillions_drawings ORDER BY date", conn)

                    if not euro_data.empty:
                        strategies = StarStrategies(euro_data)

                        st.markdown("### Generated Stars by Strategy")

                        strategy_names = ['frequency', 'balanced', 'contrarian', 'range_balanced', 
                                        'pair_frequency', 'markov', 'time_series', 'weighted_random']

                        for row in range(2):
                            cols = st.columns(4)
                            for i, strat in enumerate(strategy_names[row*4:(row+1)*4]):
                                with cols[i]:
                                    result = strategies.generate(strat)
                                    st.metric(
                                        label=strat.replace('_', ' ').title(),
                                        value=f"{result['stars'][0]}, {result['stars'][1]}",
                                        delta=f"Score: {result['score']:.0f}"
                                    )

                        stats = strategies.get_statistics()
                        with st.expander("📊 Star Statistics"):
                            st.write("**Most Frequent Stars:**", [f"⭐{s}: {f} times" for s, f in stats['most_frequent']])
                            st.write("**Most Common Pairs:**", [f"({p[0]}, {p[1]}): {f} times" for p, f in stats['most_common_pairs'][:5]])
            except Exception as e:
                st.error(f"Error generating stars: {str(e)}")

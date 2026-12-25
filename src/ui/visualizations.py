"""Visualizations tab."""

import streamlit as st

from src.utils.visualizations import (
    plot_number_pairs_heatmap,
    plot_number_frequency_chart,
    plot_hot_cold_numbers,
    plot_range_distribution,
    plot_star_frequency,
    plot_trend_over_time,
    create_all_visualizations,
)


def _draw_records(data):
    """Draws as dicts with 'date', 'numbers' and 'stars', the format the plot functions expect."""
    return [
        {
            "date": row["date"],
            "numbers": [int(row[f"n{i}"]) for i in range(1, 6)],
            "stars": [int(row["s1"]), int(row["s2"])],
        }
        for row in data.to_dict("records")
    ]


def render():
    """Render the "Visualizations" tab."""
    st.header("📊 Interactive Visualizations")

    # Lottery type selection
    viz_lottery_type = st.radio(
        "Select Lottery Type for Visualizations",
        ["Euromillions", "French Loto"],
        key="viz_lottery_type",
        horizontal=True
    )
    if viz_lottery_type == "Euromillions":
        _render_euromillions()
    else:
        _render_french_loto()


def _render_euromillions():
    """Visualizations for Euromillions."""
    if not st.session_state.data_loaded:
        st.warning("⚠️ Please load Euromillions data from the sidebar first.")
    else:
        try:
            from src.core.statistics import EuromillionsStatistics

            # Initialize statistics
            euro_stats = EuromillionsStatistics(st.session_state.processed_data)

            # Visualization selection
            viz_type = st.selectbox(
                "Select Visualization Type",
                [
                    "Number Pairs Heatmap",
                    "Number Frequency Chart",
                    "Hot vs Cold Numbers",
                    "Range Distribution",
                    "Star Frequency",
                    "Trends Over Time",
                    "All Visualizations"
                ]
            )

            if viz_type == "Number Pairs Heatmap":
                st.subheader("Number Pairs Frequency Heatmap")
                st.markdown("Interactive heatmap showing how often number pairs appear together")
                with st.spinner("Generating heatmap..."):
                    fig = plot_number_pairs_heatmap(
                        historical_data=_draw_records(st.session_state.processed_data)
                    )
                    st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "Number Frequency Chart":
                st.subheader("Number Frequency Analysis")
                top_n = st.slider("Show Top N Numbers", 10, 50, 20, key="freq_top_n")
                chart_type = st.radio("Chart Type", ["bar", "line"], horizontal=True, key="freq_chart_type")

                number_freq = euro_stats.get_frequency()
                fig = plot_number_frequency_chart(number_freq, top_n=top_n, chart_type=chart_type)
                st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "Hot vs Cold Numbers":
                st.subheader("Hot vs Cold Numbers Comparison")
                max_display = st.slider("Numbers to Display per Category", 5, 15, 10, key="hotcold_display")

                hot_numbers = euro_stats.get_hot_numbers(max_display)
                cold_numbers = euro_stats.get_cold_numbers(max_display)

                # Convert to (number, frequency) tuples
                hot_freq = [(n, euro_stats.get_frequency(n)) for n in hot_numbers]
                cold_freq = [(n, euro_stats.get_frequency(n)) for n in cold_numbers]

                fig = plot_hot_cold_numbers(hot_freq, cold_freq, max_display=max_display)
                st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "Range Distribution":
                st.subheader("Number Range Distribution")
                st.markdown("Distribution of numbers across different ranges (1-10, 11-20, etc.)")

                range_dist = euro_stats.get_number_range_distribution()
                fig = plot_range_distribution(range_dist)
                st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "Star Frequency":
                st.subheader("Lucky Star Frequency Distribution")

                star_freq = euro_stats.get_star_frequency()
                fig = plot_star_frequency(star_freq)
                st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "Trends Over Time":
                st.subheader("Number Frequency Trends Over Time")

                trend_option = st.radio(
                    "Track",
                    ["Top 5 Numbers", "Specific Number"],
                    horizontal=True,
                    key="trend_option"
                )

                if trend_option == "Specific Number":
                    specific_num = st.number_input(
                        "Enter number to track (1-50)",
                        min_value=1,
                        max_value=50,
                        value=7,
                        key="trend_specific_num"
                    )
                    fig = plot_trend_over_time(
                        _draw_records(st.session_state.processed_data),
                        number=specific_num
                    )
                else:
                    fig = plot_trend_over_time(
                        _draw_records(st.session_state.processed_data),
                        number=None
                    )

                st.plotly_chart(fig, use_container_width=True)

            elif viz_type == "All Visualizations":
                st.subheader("Comprehensive Dashboard")
                st.markdown("Generating all visualizations...")

                with st.spinner("Generating comprehensive dashboard..."):
                    figures = create_all_visualizations(
                        _draw_records(st.session_state.processed_data),
                        euro_stats
                    )

                    # Display each figure
                    if 'pairs_heatmap' in figures:
                        st.plotly_chart(figures['pairs_heatmap'], use_container_width=True)

                    col1, col2 = st.columns(2)
                    with col1:
                        if 'number_frequency' in figures:
                            st.plotly_chart(figures['number_frequency'], use_container_width=True)
                        if 'range_distribution' in figures:
                            st.plotly_chart(figures['range_distribution'], use_container_width=True)

                    with col2:
                        if 'hot_cold' in figures:
                            st.plotly_chart(figures['hot_cold'], use_container_width=True)
                        if 'star_frequency' in figures:
                            st.plotly_chart(figures['star_frequency'], use_container_width=True)

                    if 'trends' in figures:
                        st.plotly_chart(figures['trends'], use_container_width=True)

        except Exception as e:
            st.error(f"Error generating visualizations: {str(e)}")
            import traceback
            st.error(f"Traceback: {traceback.format_exc()}")


def _render_french_loto():
    """Visualizations for French Loto."""
    if not st.session_state.french_loto_data_loaded:
        st.warning("⚠️ Please load French Loto data from the sidebar first.")
    else:
        st.info("French Loto visualizations coming soon! The visualization framework supports it, just needs implementation.")

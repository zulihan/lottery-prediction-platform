"""Statistics tab."""

import streamlit as st
import pandas as pd
import plotly.express as px

from src.utils.combination_analysis import analyze_number_combinations


def render():
    """Render the "Statistics" tab."""
    st.header("Statistical Analysis")

    lottery_type = st.radio(
        "Select Lottery Type",
        ["Euromillions", "French Loto"],
        horizontal=True,
        key="stats_lottery_type"
    )
    if lottery_type == "Euromillions":
        _render_euromillions()
    else:
        _render_french_loto()


def _render_euromillions():
    """Statistics for Euromillions."""
    if not st.session_state.data_loaded:
        st.warning("Please load Euromillions data from the sidebar first.")
    else:
        # Create frequency analysis
        st.subheader("Number Frequency Analysis")

        # Count frequencies of main numbers
        main_number_cols = ['n1', 'n2', 'n3', 'n4', 'n5']
        main_numbers = pd.Series(st.session_state.processed_data[main_number_cols].values.flatten())
        main_freq = main_numbers.value_counts().sort_index()

        # Create a DataFrame for all possible numbers (1-50)
        all_main_numbers = pd.DataFrame({'number': range(1, 51)})
        main_freq_df = pd.DataFrame({'number': main_freq.index, 'frequency': main_freq.values})

        # Merge to include numbers with zero frequency
        main_freq_df = all_main_numbers.merge(main_freq_df, on='number', how='left').fillna(0)

        # Calculate star frequencies
        star_number_cols = ['s1', 's2']
        star_numbers = pd.Series(st.session_state.processed_data[star_number_cols].values.flatten())
        star_freq = star_numbers.value_counts().sort_index()

        # Create a DataFrame for all possible stars (1-12)
        all_star_numbers = pd.DataFrame({'number': range(1, 13)})
        star_freq_df = pd.DataFrame({'number': star_freq.index, 'frequency': star_freq.values})

        # Merge to include numbers with zero frequency
        star_freq_df = all_star_numbers.merge(star_freq_df, on='number', how='left').fillna(0)

        # Display bar charts for frequencies
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Main Numbers (1-50)")
            fig = px.bar(
                main_freq_df,
                x='number',
                y='frequency',
                title='Frequency of Main Numbers',
                labels={'number': 'Number', 'frequency': 'Frequency'},
                color='frequency',
                color_continuous_scale='Viridis'
            )
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            st.subheader("Star Numbers (1-12)")
            fig = px.bar(
                star_freq_df,
                x='number',
                y='frequency',
                title='Frequency of Star Numbers',
                labels={'number': 'Number', 'frequency': 'Frequency'},
                color='frequency',
                color_continuous_scale='Inferno'
            )
            st.plotly_chart(fig, use_container_width=True)

        # Hot and cold numbers
        st.subheader("Hot and Cold Numbers")
        col1, col2 = st.columns(2)

        with col1:
            st.write("Hot Numbers (Most Frequent)")
            hot_main = main_freq_df.nlargest(10, 'frequency')
            st.dataframe(hot_main)

        with col2:
            st.write("Cold Numbers (Least Frequent)")
            cold_main = main_freq_df.nsmallest(10, 'frequency')
            st.dataframe(cold_main)

        # Custom analysis
        st.subheader("Advanced Analysis")
        try:
            combination_size = st.slider("Combination Size", 1, 5, 3)
            st.write(f"Analyzing {combination_size}-number combinations...")
            # Pass the data to the analysis function
            if 'analyze_number_combinations' in globals():
                combination_analysis = analyze_number_combinations(
                    data=st.session_state.processed_data,
                    size=combination_size
                )

                if combination_analysis and 'most_frequent_combinations' in combination_analysis:
                    st.write(f"Most Frequent {combination_size}-Number Combinations:")
                    for combo, freq in combination_analysis['most_frequent_combinations']:
                        st.write(f"Numbers {combo}: {freq} occurrences")
                elif combination_analysis and 'error' in combination_analysis:
                    st.warning(combination_analysis['error'])
            else:
                st.warning("Combination analysis function not available")
        except Exception as e:
            st.error(f"Error in combination analysis: {str(e)}")


def _render_french_loto():
    """Statistics for French Loto."""
    if not st.session_state.french_loto_data_loaded:
        st.warning("Please load French Loto data from the sidebar first.")
    else:
        try:
            # Initialize the FrenchLotoStatistics module
            try:
                # Import here to ensure it's available even if global import failed
                from src.core.french_loto_statistics import FrenchLotoStatistics
                stats = FrenchLotoStatistics(st.session_state.french_loto_data)
            except Exception as e:
                st.error(f"Error initializing statistics module: {str(e)}")
                import traceback
                st.error(f"Traceback: {traceback.format_exc()}")
                stats = None

            if stats:
                # Get hot and cold numbers (returns a dict)
                hot_cold = stats.get_hot_cold_numbers()
                hot_numbers = hot_cold.get('hot_numbers', [])
                cold_numbers = hot_cold.get('cold_numbers', [])
                hot_lucky = hot_cold.get('hot_lucky', [])
                cold_lucky = hot_cold.get('cold_lucky', [])

                # Display hot and cold numbers
                st.subheader("Hot and Cold Numbers")
                col1, col2 = st.columns(2)

                with col1:
                    st.write("Hot Main Numbers (Most Frequent)")
                    st.write(hot_numbers)

                    st.write("Hot Lucky Numbers")
                    st.write(hot_lucky)

                with col2:
                    st.write("Cold Main Numbers (Least Frequent)")
                    st.write(cold_numbers)

                    st.write("Cold Lucky Numbers")
                    st.write(cold_lucky)

                # Display frequency charts
                st.subheader("Number Frequency Analysis")
                main_freq_df, lucky_freq_df = stats.get_frequency_dataframes()

                col1, col2 = st.columns(2)

                with col1:
                    st.subheader("Main Numbers (1-49)")
                    fig = px.bar(
                        main_freq_df,
                        x='number',
                        y='frequency',
                        title='Frequency of Main Numbers',
                        labels={'number': 'Number', 'frequency': 'Frequency'},
                        color='frequency',
                        color_continuous_scale='Viridis'
                    )
                    st.plotly_chart(fig, use_container_width=True)

                with col2:
                    st.subheader("Lucky Numbers (1-10)")
                    fig = px.bar(
                        lucky_freq_df,
                        x='number',
                        y='frequency',
                        title='Frequency of Lucky Numbers',
                        labels={'number': 'Number', 'frequency': 'Frequency'},
                        color='frequency',
                        color_continuous_scale='Inferno'
                    )
                    st.plotly_chart(fig, use_container_width=True)

                # Display distribution analysis
                st.subheader("Number Distribution Analysis")
                dist_stats = stats.get_distribution_stats()

                st.write("Even/Odd Distribution")
                st.write(f"Most common pattern: {dist_stats['even_odd_pattern']}")

                st.write("Low/High Distribution")
                st.write(f"Most common pattern: {dist_stats['low_high_pattern']}")

                # Display time-based trends
                st.subheader("Recency Analysis")
                recent_freq = stats.get_recency_stats(draws=20)

                st.write("Recent Trends (Last 20 Draws)")
                st.write(f"Most frequent numbers in recent draws: {recent_freq['hot_numbers']}")
                st.write(f"Most frequent lucky numbers in recent draws: {recent_freq['hot_lucky']}")

        except Exception as e:
            st.error(f"Error in French Loto statistics analysis: {str(e)}")

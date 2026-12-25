"""Failure Analysis tab."""

import logging
import streamlit as st
import pandas as pd

from src.utils.evaluation import FailureAnalyzer

logger = logging.getLogger(__name__)


def render():
    """Render the "Failure Analysis" tab."""
    st.header("🔍 Failure Analysis")
    st.markdown("Analyze why your predictions didn't match the winning numbers and get actionable recommendations.")

    if FailureAnalyzer is None:
        st.error("Failure Analysis module not available.")
    else:
        # Lottery type selection
        analysis_lottery_type = st.radio(
            "Select Lottery Type for Analysis",
            ["Euromillions", "French Loto"],
            key="analysis_lottery_type",
            horizontal=True
        )

        st.subheader("📋 Your Predictions")

        # Manual entry of predictions
        num_predictions = st.number_input(
            "Number of combinations to analyze",
            min_value=1,
            max_value=20,
            value=5,
            key="num_predictions_to_analyze"
        )

        predictions = []
        if analysis_lottery_type == "Euromillions":
            st.write("Enter your predicted combinations:")
            for i in range(num_predictions):
                with st.expander(f"Combination {i+1}"):
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        numbers = st.multiselect(
                            "Numbers (select 5)",
                            list(range(1, 51)),
                            key=f"pred_numbers_{i}",
                            max_selections=5
                        )
                    with col2:
                        stars = st.multiselect(
                            "Stars (select 2)",
                            list(range(1, 13)),
                            key=f"pred_stars_{i}",
                            max_selections=2
                        )

                    if len(numbers) == 5 and len(stars) == 2:
                        predictions.append({
                            'numbers': sorted(numbers),
                            'stars': sorted(stars)
                        })

            st.subheader("🎯 Actual Winning Numbers")
            col1, col2 = st.columns([3, 1])
            with col1:
                winning_numbers = st.multiselect(
                    "Winning Numbers (select 5)",
                    list(range(1, 51)),
                    key="winning_numbers_analysis",
                    max_selections=5
                )
            with col2:
                winning_stars = st.multiselect(
                    "Winning Stars (select 2)",
                    list(range(1, 13)),
                    key="winning_stars_analysis",
                    max_selections=2
                )

        else:  # French Loto
            st.write("Enter your predicted combinations:")
            for i in range(num_predictions):
                with st.expander(f"Combination {i+1}"):
                    col1, col2 = st.columns([4, 1])
                    with col1:
                        numbers = st.multiselect(
                            "Numbers (select 5)",
                            list(range(1, 50)),
                            key=f"pred_loto_numbers_{i}",
                            max_selections=5
                        )
                    with col2:
                        lucky = st.selectbox(
                            "Lucky Number",
                            list(range(1, 11)),
                            key=f"pred_loto_lucky_{i}"
                        )

                    if len(numbers) == 5:
                        predictions.append({
                            'numbers': sorted(numbers),
                            'stars': []  # Not used for Loto but keep structure consistent
                        })

            st.subheader("🎯 Actual Winning Numbers")
            col1, col2 = st.columns([4, 1])
            with col1:
                winning_numbers = st.multiselect(
                    "Winning Numbers (select 5)",
                    list(range(1, 50)),
                    key="winning_loto_numbers_analysis",
                    max_selections=5
                )
            with col2:
                winning_lucky = st.selectbox(
                    "Winning Lucky Number",
                    list(range(1, 11)),
                    key="winning_loto_lucky_analysis"
                )
            winning_stars = []  # Not used for Loto

        # Analyze button
        if st.button("🔍 Analyze Predictions", type="primary"):
            if len(predictions) > 0 and len(winning_numbers) == 5:
                with st.spinner("Analyzing predictions..."):
                    try:
                        analyzer = FailureAnalyzer()
                        results = analyzer.analyze_predictions(
                            predictions,
                            winning_numbers,
                            winning_stars if analysis_lottery_type == "Euromillions" else []
                        )

                        # Display results
                        st.success("✅ Analysis Complete!")

                        # Summary metrics
                        col1, col2, col3, col4 = st.columns(4)
                        with col1:
                            st.metric(
                                "Overused Numbers",
                                len(results['overused_numbers']['numbers'])
                            )
                        with col2:
                            st.metric(
                                "Missing Numbers",
                                results['missing_numbers']['count']
                            )
                        with col3:
                            st.metric(
                                "Missing %",
                                f"{results['missing_numbers']['percentage']:.0f}%"
                            )
                        with col4:
                            if analysis_lottery_type == "Euromillions":
                                st.metric(
                                    "Star Hit Rate",
                                    f"{results['star_analysis']['hit_rate']:.0f}%"
                                )

                        # Detailed Analysis
                        st.subheader("📊 Detailed Analysis")

                        # Overused numbers
                        if results['overused_numbers']['numbers']:
                            with st.expander("⚠️ Overused Numbers"):
                                st.write("These numbers appeared too many times in your predictions:")
                                for num, count in sorted(
                                    results['overused_numbers']['numbers'].items(),
                                    key=lambda x: x[1],
                                    reverse=True
                                ):
                                    won = "✓ WON" if num in winning_numbers else "✗ LOST"
                                    st.write(f"- Number **{num}**: used {count} times - {won}")

                        # Missing numbers
                        if results['missing_numbers']['numbers']:
                            with st.expander("❌ Missing Winning Numbers"):
                                st.write("These winning numbers were not in any of your predictions:")
                                missing_nums = ", ".join([f"**{n}**" for n in sorted(results['missing_numbers']['numbers'])])
                                st.write(missing_nums)

                        # Range distribution
                        with st.expander("📍 Range Distribution Analysis"):
                            st.write("Comparison of number ranges:")
                            range_df = pd.DataFrame({
                                'Range': list(results['range_analysis']['winning_distribution'].keys()),
                                'Winning': list(results['range_analysis']['winning_distribution'].values()),
                                'Your Predictions': list(results['range_analysis']['our_distribution'].values())
                            })
                            st.dataframe(range_df, use_container_width=True)

                            if results['range_analysis']['underrepresented_ranges']:
                                st.warning("⚠️ Underrepresented ranges:")
                                for gap in results['range_analysis']['underrepresented_ranges']:
                                    st.write(f"- **{gap['range']}**: needed {gap['winning_count']}, had {gap['our_count']}")

                        # Recommendations
                        st.subheader("💡 Recommendations")
                        for i, rec in enumerate(results['recommendations'], 1):
                            st.info(f"**{i}.** {rec}")

                    except Exception as e:
                        st.error(f"Error during analysis: {str(e)}")
                        logger.error(f"Failure analysis error: {e}")
            else:
                st.warning("Please enter at least one complete prediction and the winning numbers.")

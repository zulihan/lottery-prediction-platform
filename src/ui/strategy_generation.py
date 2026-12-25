"""Strategy Generation tab."""

import streamlit as st
import json
from datetime import date, datetime

from src.core.strategies import PredictionStrategies
from src.core.french_loto_strategy import FrenchLotoStrategy
from src.utils.strategy_recommendation import get_strategy_info_text, get_base_strategy_name
from src.core.ensemble import EnsembleStrategies
from src.ui.backtest_view import run_comprehensive_backtest, render_backtest_results


def render():
    """Render the "Strategy Generation" tab."""
    st.header("Strategy Generation")

    lottery_type = st.radio(
        "Select Lottery Type",
        ["Euromillions", "French Loto"],
        horizontal=True,
        key="strategy_lottery_type"
    )
    if lottery_type == "Euromillions":
        _render_euromillions()
    else:
        _render_french_loto()


def _render_euromillions():
    """Strategy Generation for Euromillions."""
    if not st.session_state.data_loaded:
        st.warning("Please load Euromillions data from the sidebar first.")
    else:
        # Strategy options
        st.subheader("Strategy Parameters")

        # Initialize strategies
        try:
            # Create a simple statistics class for Euromillions data
            from src.core.statistics import EuromillionsStatistics
            euro_stats = EuromillionsStatistics(st.session_state.processed_data)
            strategies = PredictionStrategies(euro_stats)

            # Initialize ensemble strategies
            ensemble_strategies = EnsembleStrategies(base_strategies=strategies)
        except Exception as e:
            st.error(f"Error initializing prediction strategies: {str(e)}")
            strategies = None
            ensemble_strategies = None

        if strategies:
            # Information about strategy performance
            st.info(get_strategy_info_text())

            # Strategy selection
            strategy_type = st.selectbox(
                "Select Strategy",
                [
                    "Risk/Reward Balance ⭐",
                    "Frequency Analysis ⭐",
                    "Markov Chain Model ⭐",
                    "Time Series Analysis ⭐",
                    "Fibonacci-Filtered Hybrid ⭐⭐",
                    "Strategic Fusion Ensemble ⭐⭐",
                    "Bayesian Inference",
                    "Coverage Optimization",
                    "Temporal Patterns",
                    "Stratified Sampling",
                    "Anti-Cognitive Bias",
                    "Mixed Strategy"
                ]
            )


            # Function to process strategy name that might have star symbols
            base_strategy_type = get_base_strategy_name(strategy_type)
            # Parameters for each strategy
            if base_strategy_type == "Frequency Analysis":
                recency_weight = st.slider(
                    "Recency Weight",
                    0.0, 1.0, 0.3,
                    help="Higher values give more importance to recent draws"
                )

            elif base_strategy_type == "Temporal Patterns":
                pattern_depth = st.slider(
                    "Pattern Recognition Depth",
                    1, 10, 3,
                    help="Number of historical patterns to consider"
                )

            elif base_strategy_type == "Stratified Sampling":
                confidence = st.slider(
                    "Confidence Level",
                    0.0, 1.0, 0.8,
                    help="Higher values lead to more conservative predictions"
                )

            elif base_strategy_type == "Coverage Optimization":
                balance = st.slider(
                    "Coverage Balance",
                    0.0, 1.0, 0.6,
                    help="Balance between number density and range coverage"
                )

            elif base_strategy_type == "Bayesian Inference":
                recent_draws_count = st.slider(
                    "Recent Draws to Consider",
                    5, 50, 20,
                    help="Number of recent draws to factor into the Bayesian model"
                )
                prior_strength = st.slider(
                    "Prior Strength",
                    0.1, 5.0, 1.0,
                    help="Strength of the prior distribution"
                )

            elif base_strategy_type == "Risk/Reward Balance":
                risk_level = st.slider(
                    "Risk Level",
                    0.0, 1.0, 0.5,
                    help="Higher values favor high-risk, high-reward combinations"
                )

            elif base_strategy_type == "Markov Chain Model":
                lag = st.slider(
                    "Lag Parameter",
                    1, 10, 1,
                    help="Lag for Markov chain transitions"
                )

            elif base_strategy_type == "Time Series Analysis":
                window_size = st.slider(
                    "Window Size",
                    5, 30, 10,
                    help="Window size for time series analysis"
                )

            elif base_strategy_type == "Fibonacci-Filtered Hybrid":
                num_per_strategy = st.slider(
                    "Candidates per Strategy",
                    4, 12, 8,
                    help="Number of candidates to generate from each base strategy before filtering"
                )

            elif base_strategy_type == "Strategic Fusion Ensemble":
                fusion_types = st.multiselect(
                    "Fusion Types",
                    ["cross_strategy", "averaging", "frequency_weighted"],
                    default=["cross_strategy", "averaging"],
                    help="Select which fusion methods to use"
                )

            # Number of combinations to generate
            num_combinations = st.slider("Number of Combinations", 1, 10, 5)

            # Separate star strategy option
            use_separate_stars = st.checkbox(
                "⭐ Use separate strategy for Stars",
                key="euro_use_separate_stars",
                help="Enable to select a different optimization strategy for the stars (1-12)"
            )

            if use_separate_stars:
                star_strategy_choice = st.selectbox(
                    "⭐ Strategy for Stars",
                    [
                        "frequency - Most frequent stars",
                        "balanced - Mix frequent + medium",
                        "contrarian - Least frequent (overdue)",
                        "range_balanced - Balance 1-6 vs 7-12",
                        "pair_frequency - Most common pairs",
                        "markov - Based on transitions",
                        "time_series - Recent trends",
                        "weighted_random - Weighted by frequency"
                    ],
                    key="euro_star_strategy"
                )

            # Generate combinations
            generate_button = st.button("Generate Combinations")

            if generate_button:
                with st.spinner(f"Generating {num_combinations} combinations using {strategy_type}..."):
                    try:
                        combinations = []

                        if base_strategy_type == "Frequency Analysis":
                            combinations = strategies.frequency_strategy(
                                num_combinations=num_combinations,
                                recency_weight=recency_weight
                            )

                        elif base_strategy_type == "Temporal Patterns":
                            combinations = strategies.temporal_pattern_strategy(
                                num_combinations=num_combinations,
                                pattern_depth=pattern_depth
                            )

                        elif base_strategy_type == "Stratified Sampling":
                            combinations = strategies.stratified_sampling_strategy(
                                num_combinations=num_combinations,
                                confidence=confidence
                            )

                        elif base_strategy_type == "Coverage Optimization":
                            combinations = strategies.coverage_optimization_strategy(
                                num_combinations=num_combinations,
                                balance=balance
                            )

                        elif base_strategy_type == "Bayesian Inference":
                            combinations = strategies.bayesian_strategy(
                                num_combinations=num_combinations,
                                prior_type="adaptive",
                                recent_draws_count=recent_draws_count,
                                prior_strength=prior_strength
                            )

                        elif base_strategy_type == "Risk/Reward Balance":
                            combinations = strategies.risk_reward_strategy(
                                num_combinations=num_combinations,
                                risk_level=risk_level
                            )

                        elif base_strategy_type == "Markov Chain Model":
                            combinations = strategies.markov_strategy(
                                num_combinations=num_combinations,
                                lag=lag
                            )

                        elif base_strategy_type == "Time Series Analysis":
                            combinations = strategies.time_series_strategy(
                                num_combinations=num_combinations,
                                window_size=window_size
                            )

                        elif base_strategy_type == "Anti-Cognitive Bias":
                            combinations = strategies.cognitive_bias_strategy(
                                num_combinations=num_combinations
                            )

                        elif base_strategy_type == "Mixed Strategy":
                            combinations = strategies.mixed_strategy(
                                num_combinations=num_combinations
                            )

                        elif base_strategy_type == "Fibonacci-Filtered Hybrid":
                            if ensemble_strategies:
                                combinations = ensemble_strategies.fibonacci_filtered_hybrid_strategy(
                                    num_combinations=num_combinations,
                                    num_per_strategy=num_per_strategy
                                )
                            else:
                                st.error("Ensemble strategies not available")
                                combinations = []

                        elif base_strategy_type == "Strategic Fusion Ensemble":
                            if ensemble_strategies:
                                # Use fusion_types from multiselect, or default if empty
                                selected_fusion = fusion_types if fusion_types else ["cross_strategy", "averaging"]
                                combinations = ensemble_strategies.strategic_fusion_ensemble(
                                    num_combinations=num_combinations,
                                    fusion_types=selected_fusion
                                )
                            else:
                                st.error("Ensemble strategies not available")
                                combinations = []

                        # Replace stars with separate strategy if enabled
                        if use_separate_stars and combinations:
                            try:
                                from src.core.lucky_number_strategies import StarStrategies
                                star_strategy_obj = StarStrategies(st.session_state.processed_data)
                                star_strat_name = star_strategy_choice.split(" - ")[0]

                                for combo in combinations:
                                    star_result = star_strategy_obj.generate(star_strat_name)
                                    combo['stars'] = star_result['stars']
                                    combo['strategy'] = f"{base_strategy_type} + Stars:{star_strat_name}"

                                st.info(f"⭐ Stars generated using: {star_strat_name}")
                            except Exception as e:
                                st.warning(f"Could not apply separate star strategy: {e}")

                        # Display generated combinations
                        if combinations:
                            st.subheader("Generated Combinations")

                            for i, combo in enumerate(combinations):
                                col1, col2, col3 = st.columns([3, 2, 1])

                                with col1:
                                    st.write(f"**Combination {i+1}**")
                                    numbers_str = ", ".join([str(n) for n in combo['numbers']])
                                    stars_str = ", ".join([str(s) for s in combo['stars']])
                                    st.write(f"Numbers: {numbers_str}")
                                    st.write(f"Stars: {stars_str}")

                                with col2:
                                    if 'score' in combo:
                                        st.write(f"Score: {combo['score']:.2f}")
                                    if 'rationale' in combo:
                                        st.write(f"Rationale: {combo['rationale']}")

                                with col3:
                                    # Save to database button
                                    if st.button(f"Save #{i+1}", key=f"save_combo_{i}"):
                                        try:
                                            from src.core.database import GeneratedCombination, get_session

                                            # Create new combination record
                                            new_combo = GeneratedCombination(
                                                created_at=date.today(),
                                                numbers=json.dumps(combo['numbers']),
                                                stars=json.dumps(combo['stars']),
                                                strategy=strategy_type,
                                                score=combo.get('score', 0.0)
                                            )

                                            # Save to database
                                            session = get_session()
                                            session.add(new_combo)
                                            session.commit()
                                            session.close()

                                            st.success(f"Combination #{i+1} saved successfully!")
                                        except Exception as e:
                                            st.error(f"Error saving combination: {str(e)}")

                    except Exception as e:
                        st.error(f"Error generating combinations: {str(e)}")


def _render_french_loto():
    """Strategy Generation for French Loto."""
    if not st.session_state.french_loto_data_loaded:
        st.warning("Please load French Loto data from the sidebar first.")
    else:
        # Initialize strategies
        try:
            # Create a statistics class for French Loto data
            from src.core.french_loto_statistics import FrenchLotoStatistics
            loto_stats = FrenchLotoStatistics(st.session_state.french_loto_data)
            strategies = FrenchLotoStrategy(loto_stats)
        except Exception as e:
            st.error(f"Error initializing French Loto strategies: {str(e)}")
            strategies = None

        if strategies:
            # Intelligent Recommendations Section
            st.subheader("🎯 Intelligent Strategy Recommendations")

            # Display performance analysis
            with st.expander("📊 Strategy Performance Analysis", expanded=True):
                st.markdown("""
                **Walk-forward backtest**: each strategy is scored on the latest draws using only
                the draws that came before, then compared with what pure chance gives.
                """)

                # Mini backtest configuration
                col1, col2 = st.columns([3, 2])
                with col1:
                    num_preds_mini = st.number_input(
                        "Grids per draw",
                        min_value=5,
                        max_value=30,
                        value=15,
                        key="loto_mini_backtest_num_preds",
                        help="Lower values = faster, higher values = more accurate"
                    )
                with col2:
                    st.write("")
                    run_mini_backtest = st.button(
                        "🔄 Run Quick Backtest",
                        type="secondary",
                        key="run_loto_mini_backtest"
                    )

                # Run mini backtest for recommendations
                if run_mini_backtest or 'loto_mini_backtest_results' in st.session_state:
                    with st.spinner("Running walk-forward backtest... This may take a minute..."):
                        mini_results = run_comprehensive_backtest("french_loto", num_preds_mini)
                    if mini_results is not None and len(mini_results) > 0:
                        st.session_state.loto_mini_backtest_results = mini_results
                        render_backtest_results(mini_results, "Lucky", compact=True)
                    else:
                        st.error("Backtest failed. Please check your data.")
                else:
                    st.info("👆 Click 'Run Quick Backtest' to compare the strategies with chance on your data.")

            # Quick Generate Section
            st.subheader("🚀 Quick Generate Optimal Combinations")

            col1, col2 = st.columns([1, 2])

            with col1:
                num_combos = st.number_input("Number of combinations", min_value=1, max_value=10, value=2, key="loto_quick_num")

            with col2:
                use_separate_lucky = st.checkbox(
                    "🍀 Use separate strategy for Lucky Number",
                    key="loto_use_separate_lucky",
                    help="Enable to select a different optimization strategy for the lucky number"
                )

            # Strategy selection columns
            if use_separate_lucky:
                col1, col2, col3 = st.columns([2, 2, 1])
            else:
                col1, col2, col3 = st.columns([3, 0.01, 1])  # Hide middle column

            with col1:
                strategy_choice = st.selectbox(
                    "Strategy for Main Numbers" if use_separate_lucky else "Recommended Strategy",
                    [
                        "Stratified Sampling 🥇 (Best Avg Score)",
                        "Anti-Cognitive Bias 🥈 (High Win Rate)",
                        "Time Series Analysis 🥉 (Balanced)",
                        "Temporal Patterns ⭐ (Pattern-Based)",
                        "Risk/Reward Balance ⭐ (Optimized Risk)",
                        "Markov Chain Model ⭐ (Sequential)",
                        "Frequency Analysis ⭐ (Consistent)",
                        "Coverage Optimization ⭐ (Range Coverage)",
                        "Bayesian Inference ⭐ (Probabilistic)",
                        "Mixed Strategy (Blend of Top 3)"
                    ],
                    key="loto_quick_strategy"
                )

            if use_separate_lucky:
                with col2:
                    lucky_strategy_choice = st.selectbox(
                        "🍀 Strategy for Lucky Number",
                        [
                            "frequency - Most frequent historically",
                            "balanced - Mix frequent + medium",
                            "contrarian - Least frequent (overdue)",
                            "time_series - Recent trends",
                            "hot_cold - Balance hot/cold",
                            "range_balanced - Balance 1-5 vs 6-10",
                            "weighted_random - Weighted by frequency"
                        ],
                        key="loto_lucky_strategy"
                    )

            with col3:
                st.write("")  # Spacing
                st.write("")  # Spacing
                quick_generate = st.button("✨ Generate", type="primary", key="loto_quick_generate")

            if quick_generate:
                with st.spinner(f"Generating {num_combos} optimal combinations using {strategy_choice}..."):
                    try:
                        # Import lucky number strategies if using separate strategy
                        lucky_strategy_obj = None
                        if use_separate_lucky:
                            try:
                                from src.core.lucky_number_strategies import LuckyNumberStrategies
                                lucky_strategy_obj = LuckyNumberStrategies(st.session_state.french_loto_data)
                                lucky_strat_name = lucky_strategy_choice.split(" - ")[0]  # Extract strategy name
                            except Exception as e:
                                st.warning(f"Could not load lucky number strategies: {e}. Using default.")
                                use_separate_lucky = False

                        # Extract base strategy name
                        if "Stratified Sampling" in strategy_choice:
                            base_strategy = "Stratified Sampling"
                            combinations = strategies.stratified_sampling_strategy(
                                num_combinations=num_combos,
                                strata_type="pattern",
                                balance_factor=0.7
                            )
                        elif "Anti-Cognitive Bias" in strategy_choice:
                            base_strategy = "Anti-Cognitive Bias"
                            combinations = strategies.cognitive_bias_strategy(
                                num_combinations=num_combos
                            )
                        elif "Time Series" in strategy_choice:
                            base_strategy = "Time Series Analysis"
                            window_size = 10
                            combinations = strategies.time_series_strategy(
                                num_combinations=num_combos,
                                window_size=window_size
                            )
                        elif "Temporal Patterns" in strategy_choice:
                            base_strategy = "Temporal Patterns"
                            combinations = strategies.temporal_pattern_strategy(
                                num_combinations=num_combos,
                                pattern_depth=3
                            )
                        elif "Risk/Reward" in strategy_choice:
                            base_strategy = "Risk/Reward Balance"
                            risk_level = 0.5  # Balanced risk
                            combinations = strategies.risk_reward_strategy(
                                num_combinations=num_combos,
                                risk_level=risk_level
                            )
                        elif "Markov" in strategy_choice:
                            base_strategy = "Markov Chain Model"
                            lag = 3
                            combinations = strategies.markov_strategy(
                                num_combinations=num_combos,
                                lag=lag
                            )
                        elif "Frequency" in strategy_choice:
                            base_strategy = "Frequency Analysis"
                            recency_weight = 0.3
                            combinations = strategies.frequency_strategy(
                                num_combinations=num_combos,
                                recent_weight=recency_weight
                            )
                        elif "Coverage Optimization" in strategy_choice:
                            base_strategy = "Coverage Optimization"
                            combinations = strategies.coverage_optimization_strategy(
                                num_combinations=num_combos,
                                balance=0.6
                            )
                        elif "Bayesian" in strategy_choice:
                            base_strategy = "Bayesian Inference"
                            combinations = strategies.bayesian_strategy(
                                num_combinations=num_combos,
                                recent_draws_count=20
                            )
                        else:  # Mixed Strategy
                            base_strategy = "Mixed Strategy"
                            combinations = strategies.mixed_strategy(
                                num_combinations=num_combos
                            )

                        # Replace lucky numbers with separate strategy if enabled
                        if use_separate_lucky and lucky_strategy_obj and combinations:
                            for combo in combinations:
                                lucky_result = lucky_strategy_obj.generate(lucky_strat_name)
                                if 'lucky_number' in combo:
                                    combo['lucky_number'] = lucky_result['lucky_number']
                                elif 'lucky' in combo:
                                    combo['lucky'] = lucky_result['lucky_number']
                                # Update strategy name to reflect both
                                combo['strategy'] = f"{base_strategy} + Lucky:{lucky_strat_name}"

                        if combinations:
                            if use_separate_lucky:
                                st.success(f"✅ Generated {len(combinations)} optimal combinations using {base_strategy} (numbers) + {lucky_strat_name} (lucky)!")
                            else:
                                st.success(f"✅ Generated {len(combinations)} optimal combinations using {base_strategy}!")
                            st.subheader("🎲 Your Optimal Combinations")

                            for i, combo in enumerate(combinations):
                                with st.container():
                                    col1, col2, col3 = st.columns([3, 2, 1])

                                    with col1:
                                        st.markdown(f"### Combination {i+1}")
                                        if 'main_numbers' in combo:
                                            numbers_str = ", ".join([str(n) for n in combo['main_numbers']])
                                            st.markdown(f"**Numbers:** {numbers_str}")
                                            st.markdown(f"**Lucky Number:** {combo.get('lucky_number', 'N/A')}")
                                        else:
                                            numbers_str = ", ".join([str(n) for n in combo.get('numbers', [])])
                                            stars_str = ", ".join([str(s) for s in combo.get('stars', [])])
                                            st.markdown(f"**Numbers:** {numbers_str}")
                                            st.markdown(f"**Stars:** {stars_str}")

                                    with col2:
                                        if 'score' in combo:
                                            st.metric("Score", f"{combo['score']:.2f}")
                                        if 'strategy' in combo:
                                            st.caption(f"Strategy: {combo['strategy']}")

                                    with col3:
                                        # Save to database button
                                        if st.button(f"💾 Save", key=f"loto_quick_save_{i}"):
                                            try:
                                                from src.core.database import FrenchLotoPrediction, get_session

                                                if 'main_numbers' in combo:
                                                    numbers_list = combo['main_numbers']
                                                    lucky = combo.get('lucky_number', None)
                                                else:
                                                    numbers_list = combo.get('numbers', [])
                                                    lucky = combo.get('lucky', None)

                                                numbers_str = "-".join([str(n) for n in numbers_list])

                                                new_combo = FrenchLotoPrediction(
                                                    date_generated=date.today(),
                                                    numbers=numbers_str,
                                                    lucky=lucky,
                                                    strategy=base_strategy,
                                                    score=combo.get('score', 0.0)
                                                )

                                                session = get_session()
                                                session.add(new_combo)
                                                session.commit()
                                                session.close()

                                                st.success(f"✅ Combination {i+1} saved!")
                                            except Exception as e:
                                                st.error(f"Error saving: {str(e)}")

                                    st.divider()

                        # Store combinations in session state for mixing (append, don't replace)
                        if 'loto_generated_combinations' not in st.session_state:
                            st.session_state.loto_generated_combinations = []
                        # Add new combinations to existing ones
                        st.session_state.loto_generated_combinations.extend(combinations)
                        st.info(f"💾 {len(combinations)} combination(s) added to mixing pool (Total: {len(st.session_state.loto_generated_combinations)})")

                    except Exception as e:
                        st.error(f"Error generating combinations: {str(e)}")
                        import traceback
                        st.error(f"Traceback: {traceback.format_exc()}")

            # Mix Combinations Section
            st.divider()
            st.subheader("🔀 Mix Combinations for Maximum Score")
            st.markdown("Combine multiple combinations to create an optimal new combination with the highest possible score.")

            # Initialize session state if needed
            if 'loto_generated_combinations' not in st.session_state:
                st.session_state.loto_generated_combinations = []

            # Always get fresh reference to session state
            available_combos = st.session_state.loto_generated_combinations.copy() if st.session_state.loto_generated_combinations else []

            # Management buttons
            col_reset, col_add_manual, col_count = st.columns([1, 1, 2])

            with col_reset:
                if st.button("🗑️ Reset All", key="loto_reset_combos", help="Clear all combinations from mixing pool"):
                    st.session_state.loto_generated_combinations = []
                    st.rerun()

            with col_add_manual:
                # Use session state to keep form open
                if 'loto_show_manual_form' not in st.session_state:
                    st.session_state.loto_show_manual_form = False

                if st.button("➕ Add Manual Combination", key="loto_show_manual", help="Add a combination manually"):
                    st.session_state.loto_show_manual_form = not st.session_state.loto_show_manual_form
                    st.rerun()

            with col_count:
                # Get fresh count
                current_count = len(st.session_state.loto_generated_combinations)
                st.caption(f"**Total combinations in pool:** {current_count}")

            # Manual combination input form
            if st.session_state.loto_show_manual_form:
                with st.expander("➕ Add Manual Combination", expanded=True):
                    with st.form(key="loto_manual_combo_form"):
                        st.markdown("Enter a combination manually:")

                        col1, col2, col3, col4, col5 = st.columns(5)
                        with col1:
                            n1 = st.number_input("Number 1", min_value=1, max_value=49, value=1, key="manual_n1")
                        with col2:
                            n2 = st.number_input("Number 2", min_value=1, max_value=49, value=2, key="manual_n2")
                        with col3:
                            n3 = st.number_input("Number 3", min_value=1, max_value=49, value=3, key="manual_n3")
                        with col4:
                            n4 = st.number_input("Number 4", min_value=1, max_value=49, value=4, key="manual_n4")
                        with col5:
                            n5 = st.number_input("Number 5", min_value=1, max_value=49, value=5, key="manual_n5")

                        lucky = st.number_input("Lucky Number", min_value=1, max_value=10, value=1, key="manual_lucky")

                        manual_score = st.slider("Score (optional)", min_value=0.0, max_value=100.0, value=75.0, key="manual_score")

                        manual_strategy = st.text_input("Strategy Name (optional)", value="Manual Entry", key="manual_strategy")

                        col_submit, col_close = st.columns([1, 1])
                        with col_submit:
                            submit_manual = st.form_submit_button("✅ Add to Pool", type="primary")
                        with col_close:
                            if st.form_submit_button("❌ Close"):
                                st.session_state.loto_show_manual_form = False
                                st.rerun()

                        if submit_manual:
                            # Validate numbers are unique
                            numbers = [int(n1), int(n2), int(n3), int(n4), int(n5)]
                            if len(set(numbers)) != 5:
                                st.error("❌ All 5 numbers must be unique!")
                            else:
                                manual_combo = {
                                    'main_numbers': sorted(numbers),
                                    'lucky_number': int(lucky),
                                    'score': float(manual_score),
                                    'strategy': manual_strategy,
                                    'date_generated': datetime.now().strftime('%Y-%m-%d')
                                }
                                st.session_state.loto_generated_combinations.append(manual_combo)
                                st.success(f"✅ Added manual combination: {sorted(numbers)} (Lucky: {lucky})")
                                # Keep form open for adding more
                                st.rerun()

            # Always show available combinations (even if less than 2)
            current_combos = st.session_state.loto_generated_combinations
            if len(current_combos) > 0:
                # Display available combinations
                st.markdown("**Available Combinations to Mix:**")

                # Create checkboxes for selection with delete option
                selected_indices = []

                # Group combinations in rows of 3
                for row_start in range(0, len(current_combos), 3):
                    cols = st.columns(3)
                    row_combos = current_combos[row_start:row_start+3]

                    for col_idx, (i, combo) in enumerate(zip(range(row_start, row_start+len(row_combos)), row_combos)):
                        with cols[col_idx]:
                            if 'main_numbers' in combo:
                                numbers_str = ", ".join([str(n) for n in combo['main_numbers']])
                                lucky_str = str(combo.get('lucky_number', 'N/A'))
                                score = combo.get('score', 0)
                                strategy = combo.get('strategy', 'Unknown')
                            else:
                                numbers_str = ", ".join([str(n) for n in combo.get('numbers', [])])
                                lucky_str = "N/A"
                                score = combo.get('score', 0)
                                strategy = combo.get('strategy', 'Unknown')

                            # Container for each combo
                            with st.container():
                                # Checkbox for selection
                                if st.checkbox(
                                    f"Combo {i+1}",
                                    key=f"loto_mix_select_{i}",
                                    value=(i < 2 and row_start == 0)  # Pre-select first 2
                                ):
                                    selected_indices.append(i)

                                # Display combo info
                                st.markdown(f"**Score:** {score:.1f}")
                                st.caption(f"Numbers: {numbers_str}")
                                st.caption(f"Lucky: {lucky_str}")
                                st.caption(f"Strategy: {strategy}")

                                # Delete button
                                if st.button("🗑️", key=f"loto_delete_{i}", help="Remove this combination"):
                                    if i < len(st.session_state.loto_generated_combinations):
                                        st.session_state.loto_generated_combinations.pop(i)
                                        st.rerun()

                                st.divider()

                # Show previously mixed combo if available
                if 'loto_mixed_combo' in st.session_state:
                    st.subheader("🎯 Last Mixed Combination (Ready to Save)")
                    last_mixed = st.session_state.loto_mixed_combo
                    col1, col2, col3 = st.columns([3, 2, 1])
                    with col1:
                        nums_str = ", ".join([str(n) for n in last_mixed['main_numbers']])
                        st.markdown(f"**Numbers:** {nums_str}")
                        st.markdown(f"**Lucky:** {last_mixed.get('lucky_number', 'N/A')}")
                    with col2:
                        st.metric("Score", f"{last_mixed.get('score', 0):.2f}")
                    with col3:
                        if st.button("💾 Save This", key="loto_save_last_mixed", type="primary"):
                            try:
                                from src.core.database import FrenchLotoPrediction, get_session
                                numbers_str = "-".join([str(n) for n in last_mixed['main_numbers']])
                                new_combo = FrenchLotoPrediction(
                                    date_generated=date.today(),
                                    numbers=numbers_str,
                                    lucky=last_mixed.get('lucky_number'),
                                    strategy="Mixed Optimized",
                                    score=last_mixed.get('score', 0.0)
                                )
                                session = get_session()
                                session.add(new_combo)
                                session.commit()
                                session.close()
                                st.success(f"✅ Saved! Nums: {numbers_str}, Lucky: {last_mixed.get('lucky_number')}")
                                del st.session_state.loto_mixed_combo
                                st.rerun()
                            except Exception as e:
                                st.error(f"Error: {str(e)}")
                    st.divider()

                # Show mix button if at least 2 combinations are selected
                if len(selected_indices) >= 2:
                    mix_button = st.button("✨ Mix Selected Combinations", type="primary", key="loto_mix_button")

                    if mix_button:
                        with st.spinner("Mixing combinations to find optimal solution..."):
                            try:
                                selected_combos = [current_combos[i] for i in selected_indices if i < len(current_combos)]
                                mixed_combo = strategies.mix_combinations(selected_combos, max_iterations=200)

                                if mixed_combo:
                                    # Store in session state for saving later
                                    st.session_state.loto_mixed_combo = mixed_combo
                                    st.success(f"✅ Created optimal mixed combination with score {mixed_combo.get('score', 0):.2f}!")
                                    st.subheader("🎯 Your Optimized Mixed Combination")

                                    col1, col2, col3 = st.columns([3, 2, 1])

                                    with col1:
                                        st.markdown("### 🏆 Best Mixed Combination")
                                        numbers_str = ", ".join([str(n) for n in mixed_combo['main_numbers']])
                                        st.markdown(f"**Numbers:** {numbers_str}")
                                        st.markdown(f"**Lucky Number:** {mixed_combo.get('lucky_number', 'N/A')}")
                                        st.caption(f"Mixed from {len(selected_indices)} combinations")

                                    with col2:
                                        st.metric("Optimized Score", f"{mixed_combo.get('score', 0):.2f}")
                                        st.caption("Based on frequency, hot/cold analysis, and balance")

                                    with col3:
                                        save_mixed = st.button("💾 Save Mixed", key="loto_save_mixed", type="primary")

                                    # Handle save outside of columns to avoid rerun issues
                                    if save_mixed and 'loto_mixed_combo' in st.session_state:
                                        try:
                                            from src.core.database import FrenchLotoPrediction, get_session

                                            combo_to_save = st.session_state.loto_mixed_combo
                                            numbers_str = "-".join([str(n) for n in combo_to_save['main_numbers']])

                                            new_combo = FrenchLotoPrediction(
                                                date_generated=date.today(),
                                                numbers=numbers_str,
                                                lucky=combo_to_save.get('lucky_number'),
                                                strategy="Mixed Optimized",
                                                score=combo_to_save.get('score', 0.0)
                                            )

                                            session = get_session()
                                            session.add(new_combo)
                                            session.commit()
                                            session.close()

                                            st.success(f"✅ Mixed combination saved! Numbers: {numbers_str}, Lucky: {combo_to_save.get('lucky_number')}")
                                            # Clear from session state after saving
                                            del st.session_state.loto_mixed_combo
                                        except Exception as e:
                                            st.error(f"Error saving: {str(e)}")
                                            import traceback
                                            st.error(f"Details: {traceback.format_exc()}")

                                    # Show what was mixed
                                    with st.expander("📊 Mixing Details"):
                                        st.write(f"**Combined {len(selected_indices)} combinations:**")
                                        for idx in selected_indices:
                                            if idx < len(current_combos):
                                                combo = current_combos[idx]
                                            if 'main_numbers' in combo:
                                                nums = ", ".join([str(n) for n in combo['main_numbers']])
                                                st.write(f"- Combo {idx+1}: {nums} (Score: {combo.get('score', 0):.1f})")

                                        st.write(f"\n**Optimization factors considered:**")
                                        st.write("- Frequency of numbers across input combinations")
                                        st.write("- Original scores of source combinations")
                                        st.write("- Hot/cold number analysis")
                                        st.write("- Historical frequency patterns")
                                        st.write("- Even/odd balance")
                                        st.write("- Range distribution")
                                        st.write("- Sum optimization")

                            except Exception as e:
                                st.error(f"Error mixing combinations: {str(e)}")
                                import traceback
                                st.error(f"Traceback: {traceback.format_exc()}")
                else:
                    if len(current_combos) < 2:
                        st.warning(f"⚠️ You need at least 2 combinations to mix. Currently have {len(current_combos)}. Add more combinations above.")
                    else:
                        st.info(f"👆 Select at least 2 combinations to mix (currently selected: {len(selected_indices)})")
            else:
                st.info("👆 Generate some combinations first, or add them manually using the 'Add Manual Combination' button above.")

            st.divider()

            # Advanced Strategy Options
            st.subheader("⚙️ Advanced Strategy Parameters")

            # Information about strategy performance
            st.info(get_strategy_info_text())

            # Strategy selection
            strategy_type = st.selectbox(
                "Select Strategy",
                [
                    "Risk/Reward Balance ⭐",
                    "Frequency Analysis ⭐",
                    "Markov Chain Model ⭐",
                    "Time Series Analysis ⭐",
                    "Bayesian Inference",
                    "Coverage Optimization",
                    "Temporal Patterns",
                    "Stratified Sampling",
                    "Anti-Cognitive Bias",
                    "Mixed Strategy"
                ]
            )


            # Function to process strategy name that might have star symbols
            base_strategy_type = get_base_strategy_name(strategy_type)
            # Parameters for each strategy
            if base_strategy_type == "Frequency Analysis":
                recency_weight = st.slider(
                    "Recency Weight",
                    0.0, 1.0, 0.3,
                    help="Higher values give more importance to recent draws"
                )

            elif base_strategy_type == "Temporal Patterns":
                pattern_depth = st.slider(
                    "Pattern Recognition Depth",
                    1, 10, 3,
                    help="Number of historical patterns to consider"
                )

            elif base_strategy_type == "Stratified Sampling":
                confidence = st.slider(
                    "Confidence Level",
                    0.0, 1.0, 0.8,
                    help="Higher values lead to more conservative predictions"
                )

            elif base_strategy_type == "Coverage Optimization":
                balance = st.slider(
                    "Coverage Balance",
                    0.0, 1.0, 0.6,
                    help="Balance between number density and range coverage"
                )

            elif base_strategy_type == "Bayesian Inference":
                recent_draws_count = st.slider(
                    "Recent Draws to Consider",
                    5, 50, 20,
                    help="Number of recent draws to factor into the Bayesian model"
                )

            elif base_strategy_type == "Risk/Reward Balance":
                risk_level = st.slider(
                    "Risk Level",
                    0.0, 1.0, 0.5,
                    help="Higher values favor high-risk, high-reward combinations"
                )

            elif base_strategy_type == "Markov Chain Model":
                lag = st.slider(
                    "Lag Parameter",
                    1, 10, 3,
                    help="Lag for Markov chain transitions"
                )

            elif base_strategy_type == "Time Series Analysis":
                window_size = st.slider(
                    "Window Size",
                    5, 30, 10,
                    help="Window size for time series analysis"
                )

            # Number of combinations to generate
            num_combinations = st.slider("Number of Combinations", 1, 10, 5)

            # Generate combinations
            generate_button = st.button("Generate Combinations")

            if generate_button:
                with st.spinner(f"Generating {num_combinations} combinations using {strategy_type}..."):
                    try:
                        combinations = []

                        if base_strategy_type == "Frequency Analysis":
                            combinations = strategies.frequency_strategy(
                                num_combinations=num_combinations,
                                recent_weight=recency_weight
                            )

                        elif base_strategy_type == "Temporal Patterns":
                            combinations = strategies.temporal_strategy(
                                num_combinations=num_combinations,
                                lookback_period=pattern_depth * 10
                            )

                        elif base_strategy_type == "Stratified Sampling":
                            combinations = strategies.stratified_sampling_strategy(
                                num_combinations=num_combinations,
                                balance_factor=confidence
                            )

                        elif base_strategy_type == "Coverage Optimization":
                            combinations = strategies.coverage_strategy(
                                num_combinations=num_combinations,
                                balanced=(balance > 0.5)
                            )

                        elif base_strategy_type == "Bayesian Inference":
                            combinations = strategies.bayesian_strategy(
                                num_combinations=num_combinations,
                                recent_draws_count=recent_draws_count
                            )

                        elif base_strategy_type == "Risk/Reward Balance":
                            combinations = strategies.risk_reward_strategy(
                                num_combinations=num_combinations,
                                risk_level=risk_level
                            )

                        elif base_strategy_type == "Markov Chain Model":
                            combinations = strategies.markov_strategy(
                                num_combinations=num_combinations,
                                lag=lag
                            )

                        elif base_strategy_type == "Time Series Analysis":
                            combinations = strategies.time_series_strategy(
                                num_combinations=num_combinations,
                                window_size=window_size
                            )

                        elif base_strategy_type == "Anti-Cognitive Bias":
                            combinations = strategies.cognitive_bias_strategy(
                                num_combinations=num_combinations
                            )

                        elif base_strategy_type == "Mixed Strategy":
                            combinations = strategies.mixed_strategy(
                                num_combinations=num_combinations
                            )

                        # Display generated combinations
                        if combinations:
                            st.subheader("Generated Combinations")

                            for i, combo in enumerate(combinations):
                                col1, col2, col3 = st.columns([3, 2, 1])

                                with col1:
                                    st.write(f"**Combination {i+1}**")
                                    # French Loto uses 'main_numbers' and 'lucky_number', Euromillions uses 'numbers' and 'stars'
                                    if 'main_numbers' in combo:
                                        # French Loto format
                                        numbers_str = ", ".join([str(n) for n in combo['main_numbers']])
                                        st.write(f"Numbers: {numbers_str}")
                                        st.write(f"Lucky Number: {combo.get('lucky_number', 'N/A')}")
                                    else:
                                        # Euromillions format
                                        numbers_str = ", ".join([str(n) for n in combo.get('numbers', [])])
                                        stars_str = ", ".join([str(s) for s in combo.get('stars', [])])
                                        st.write(f"Numbers: {numbers_str}")
                                        st.write(f"Stars: {stars_str}")

                                with col2:
                                    if 'score' in combo:
                                        st.write(f"Score: {combo['score']:.2f}")
                                    if 'rationale' in combo:
                                        st.write(f"Rationale: {combo['rationale']}")

                                with col3:
                                    # Save to database button
                                    if st.button(f"Save #{i+1}", key=f"save_loto_combo_{i}"):
                                        try:
                                            from src.core.database import FrenchLotoPrediction, get_session

                                            # Format numbers as dash-separated string
                                            # French Loto uses 'main_numbers', Euromillions uses 'numbers'
                                            if 'main_numbers' in combo:
                                                numbers_list = combo['main_numbers']
                                                lucky = combo.get('lucky_number', None)
                                            else:
                                                numbers_list = combo.get('numbers', [])
                                                lucky = combo.get('lucky', None)

                                            numbers_str = "-".join([str(n) for n in numbers_list])

                                            # Create new prediction record
                                            new_combo = FrenchLotoPrediction(
                                                date_generated=date.today(),
                                                numbers=numbers_str,
                                                lucky=lucky,
                                                strategy=strategy_type,
                                                score=combo.get('score', 0.0)
                                            )

                                            # Save to database
                                            session = get_session()
                                            session.add(new_combo)
                                            session.commit()
                                            session.close()

                                            st.success(f"Combination #{i+1} saved successfully!")
                                        except Exception as e:
                                            st.error(f"Error saving combination: {str(e)}")

                    except Exception as e:
                        st.error(f"Error generating combinations: {str(e)}")

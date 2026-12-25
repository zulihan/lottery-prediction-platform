"""Lottery Prediction Platform: Streamlit entry point."""

import logging

import streamlit as st

from src.core.database import init_db
from src.ui import (
    add_draw,
    data_overview,
    failure_analysis,
    my_grids,
    popularity,
    results_analysis,
    sidebar,
    statistics,
    strategy_generation,
    strategy_lab,
    strategy_performance,
    visualizations,
)

# Configure logging
logging.basicConfig(level=logging.INFO)

# Initialize database
init_db()

# Set page config (must be first Streamlit command)
st.set_page_config(
    page_title="Euromillions & French Loto Prediction",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)


def main():
    """Main application function"""
    st.title("🎯 Lottery Prediction Platform")
    st.write("Advanced prediction tools for Euromillions and French Loto")

    # Initialize session state for storing data
    if 'data_loaded' not in st.session_state:
        st.session_state.data_loaded = False

    if 'processed_data' not in st.session_state:
        st.session_state.processed_data = None

    if 'french_loto_data_loaded' not in st.session_state:
        st.session_state.french_loto_data_loaded = False

    if 'french_loto_data' not in st.session_state:
        st.session_state.french_loto_data = None

    sidebar.render()
    strategy_lab.sync_registry()  # saved strategies are known to every tab

    # Create tabs for different application functionalities
    tabs = st.tabs([
        "Data Overview",
        "Statistics",
        "Strategy Generation",
        "My Grids",
        "Results Analysis",
        "Visualizations",
        "Failure Analysis",  # NEW
        "Add Latest Draw",
        "Strategy Performance",
        "Strategy Lab",
        "Unpopular Grids",
    ])

    with tabs[0]:
        data_overview.render()
    with tabs[1]:
        statistics.render()
    with tabs[2]:
        strategy_generation.render()
    with tabs[3]:
        my_grids.render()
    with tabs[4]:
        results_analysis.render()
    with tabs[5]:
        visualizations.render()
    with tabs[6]:
        failure_analysis.render()
    with tabs[7]:
        add_draw.render()
    with tabs[8]:
        strategy_performance.render()
    with tabs[9]:
        strategy_lab.render()
    with tabs[10]:
        popularity.render()


if __name__ == "__main__":
    main()

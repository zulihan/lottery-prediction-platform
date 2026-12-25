"""Data Overview tab."""

import streamlit as st
import pandas as pd
import io


def render():
    """Render the "Data Overview" tab."""
    st.header("Data Overview")

    lottery_type = st.radio(
        "Select Lottery Type",
        ["Euromillions", "French Loto"],
        horizontal=True,
        key="overview_lottery_type"
    )
    if lottery_type == "Euromillions":
        _render_euromillions()
    else:
        _render_french_loto()


def _render_euromillions():
    """Data Overview for Euromillions."""
    if not st.session_state.data_loaded:
        st.warning("Please load Euromillions data from the sidebar first.")
    else:
        # Display raw data table
        st.subheader("Euromillions Drawings")
        st.dataframe(st.session_state.processed_data)

        # Export options
        st.subheader("Export Data")
        export_format = st.radio("Choose export format:", ["CSV", "Excel"], horizontal=True)

        if st.button("Download Data"):
            if export_format == "CSV":
                csv = st.session_state.processed_data.to_csv(index=False)
                st.download_button(
                    label="Download CSV",
                    data=csv,
                    file_name="euromillions_data.csv",
                    mime="text/csv"
                )
            else:
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                    st.session_state.processed_data.to_excel(writer, sheet_name="Euromillions", index=False)
                st.download_button(
                    label="Download Excel",
                    data=output.getvalue(),
                    file_name="euromillions_data.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )


def _render_french_loto():
    """Data Overview for French Loto."""
    if not st.session_state.french_loto_data_loaded:
        st.warning("Please load French Loto data from the sidebar first.")
    else:
        # Display raw data table
        st.subheader("French Loto Drawings")
        st.dataframe(st.session_state.french_loto_data)

        # Export options
        st.subheader("Export Data")
        export_format = st.radio("Choose export format:", ["CSV", "Excel"], horizontal=True)

        if st.button("Download Data"):
            if export_format == "CSV":
                csv = st.session_state.french_loto_data.to_csv(index=False)
                st.download_button(
                    label="Download CSV",
                    data=csv,
                    file_name="french_loto_data.csv",
                    mime="text/csv"
                )
            else:
                output = io.BytesIO()
                with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                    st.session_state.french_loto_data.to_excel(writer, sheet_name="FrenchLoto", index=False)
                st.download_button(
                    label="Download Excel",
                    data=output.getvalue(),
                    file_name="french_loto_data.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )

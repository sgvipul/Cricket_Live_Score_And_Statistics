# cricbuzz_livestats/app.py

import streamlit as st

st.set_page_config(
    page_title="Cricket Live Stats",
    layout="wide"
)

st.title("Welcome to the Cricket Live Stats Dashboard 📊")
st.markdown("---")

st.header("Project Overview")
st.markdown(
    """
    This modular Streamlit application provides real-time cricket match scores, detailed scorecards, 
    and advanced data analysis features.

    **👈 Please select a page from the sidebar to begin.**
    """
)
st.subheader("Key Pages")
st.markdown(
    """
    * **Live Matches:** View current and past match scores and detailed player statistics.
    * **Top Stats:** Analyze leading batsmen and bowlers or search for any players.
    * **SQL Analytics:** SQL based Analytics on match and player statistics.
    * **CRUD Operations:** Update, Insert or Delete the player or match details.
    """
)
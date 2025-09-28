import streamlit as st
import requests
import json
import pandas as pd
from datetime import datetime


st.set_page_config(
    page_title="Live Cricket Scores",
    layout="wide",
    initial_sidebar_state="collapsed"
)


API_URL = "https://cricbuzz-cricket.p.rapidapi.com/matches/v1/live"
DETAILED_API_URL_TEMPLATE = "https://cricbuzz-cricket.p.rapidapi.com/mcenter/v1/{match_id}/scard"


HEADERS = {
    "x-rapidapi-key": "7b877a6fe0msh85e75fa50ed7055p1e2cc7jsn0fe6c740138d",
    "x-rapidapi-host": "cricbuzz-cricket.p.rapidapi.com"
}



@st.cache_data 
def fetch_live_scores():
    """Fetches live cricket match data from the Cricbuzz API."""

    try:
        response = requests.get(API_URL, headers=HEADERS, timeout=10)
        response.raise_for_status()

        data = response.json()
        

        data['fetchTimestamp'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return data

    except requests.exceptions.HTTPError as e:
        st.error(f"HTTP Error: Could not fetch live data. Status code: {e.response.status_code}")
        st.error("Please check the API key, host configuration, or your request limit.")
        return None
    except requests.exceptions.RequestException as e:
        st.error(f"Connection Error: Failed to connect to the live API. Details: {e}")
        return None
    except json.JSONDecodeError:
        st.error("Error: Received invalid JSON response from the live API.")
        return None


@st.cache_data(show_spinner="Fetching detailed scorecard...")
def fetch_detailed_scorecard(match_id):
    """Fetches detailed scorecard for a specific match ID."""

    try:
        url = DETAILED_API_URL_TEMPLATE.format(match_id=match_id)
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        
        return response.json()

    except requests.exceptions.HTTPError as e:

        if e.response.status_code == 404:
             st.warning(f"Detailed scorecard not found (404) for Match ID {match_id}. It may not be available yet.")
        else:
             st.error(f"HTTP Error fetching detailed score (Status: {e.response.status_code}).")
        return None
    except requests.exceptions.RequestException as e:
        st.error(f"Connection Error: Failed to connect to the detailed API. Details: {e}")
        return None
    except json.JSONDecodeError:
        st.error("Error: Received invalid JSON response for detailed score.")
        return None
    


@st.cache_data
def get_match_data(data):
    """Processes the live match data."""
    if not data: return {}
        
    match_data = {}
    for type_match in data.get("typeMatches", []):
        match_type = type_match.get("matchType")
        if match_type:
            if match_type not in match_data:
                match_data[match_type] = {}
            for series_match in type_match.get("seriesMatches", []):
                series_wrapper = series_match.get("seriesAdWrapper", {})
                series_name = series_wrapper.get("seriesName")
                if series_name:
                    if series_name not in match_data[match_type]:
                        match_data[match_type][series_name] = []
                    for match in series_wrapper.get("matches", []):
                        info = match.get('matchInfo', {})
                        match_details = {
                            'match_display_name': f"{info.get('team1', {}).get('teamName', 'TBD')} vs {info.get('team2', {}).get('teamName', 'TBD')}",
                            'matchId': info.get('matchId'),
                            'matchDesc': info.get('matchDesc'),
                            'matchFormat': info.get('matchFormat'),
                            'status': info.get('status'),
                            'team1_name': info.get('team1', {}).get('teamName', 'TBD'),
                            'team2_name': info.get('team2', {}).get('teamName', 'TBD'),
                            'match_score_data': match.get('matchScore', {}),
                        }
                        match_data[match_type][series_name].append(match_details)
    return match_data


def format_score_data(score_dict, team_key, team_name):
    """Converts aggregate innings score data into a DataFrame."""
    team_score = score_dict.get(team_key, {})
    records = []
    
    for key, innings_data in team_score.items():
        if key.startswith('inngs'):
            innings_num = key.replace('inngs', 'Innings ')
            records.append({
                'Innings': innings_num,
                'Runs (R)': innings_data.get('runs'),
                'Wickets (W)': innings_data.get('wickets'),
                'Overs (O)': innings_data.get('overs'),
                'Declared': 'Yes' if innings_data.get('isDeclared') else 'No', 
                'Follow-On': 'Yes' if innings_data.get('isFollowOn') else 'No',
            })
    
    df = pd.DataFrame(records)
    if not df.empty:
        df = df.set_index('Innings')
        
    return df

def format_detailed_innings(innings_data, innings_num, match_format):
    """Converts detailed batsman and bowler data into DataFrames."""
    

    batsman_records = []
    for batsman in innings_data.get('batsman', []):
        dismissal = batsman.get('outdec', 'Yet to bat / Did not bat')
        

        if dismissal == 'not out':
            display_dismissal = 'Not Out'
        elif 'Did Not Bat' in dismissal:
             display_dismissal = 'Did Not Bat'
        elif 'Yet to bat' in dismissal:
            display_dismissal = 'Yet to Bat'
        else:
            display_dismissal = 'Out: ' + dismissal
            
        batsman_records.append({
            'Batsman': batsman.get('name'),
            'Dismissal': display_dismissal,
            'R': batsman.get('runs'),
            'B': batsman.get('balls'),
            '4s': batsman.get('fours'),
            '6s': batsman.get('sixes'),
            'SR': batsman.get('strkrate'),
        })

    batsman_df = pd.DataFrame(batsman_records)
    if not batsman_df.empty:
        batsman_df = batsman_df.set_index('Batsman')
        batsman_df = batsman_df[['Dismissal', 'R', 'B', '4s', '6s', 'SR']]
        batsman_df['R'] = pd.to_numeric(batsman_df['R'], errors='coerce', downcast='integer')
        batsman_df['B'] = pd.to_numeric(batsman_df['B'], errors='coerce', downcast='integer')
    
    # --- Bowler Scorecard ---
    bowler_records = []
    for bowler in innings_data.get('bowler', []):
        bowler_records.append({
            'Bowler': bowler.get('name'),
            'O': bowler.get('overs'),
            'M': bowler.get('maidens'),
            'R': bowler.get('runs'),
            'W': bowler.get('wickets'),
            'Econ': bowler.get('economy'),
        })
    
    bowler_df = pd.DataFrame(bowler_records)
    if not bowler_df.empty:
        bowler_df = bowler_df.set_index('Bowler')
        bowler_df = bowler_df[['O', 'M', 'R', 'W', 'Econ']]
        
    # --- Extras Summary ---
    extras = innings_data.get('extras', {})
    extras_summary = (
        f"Wide: {extras.get('wides', 0)}, "
        f"No Ball: {extras.get('noballs', 0)}, "
        f"Byes: {extras.get('byes', 0)}, "
        f"Leg Byes: {extras.get('legbyes', 0)} "
        f"(Total: **{extras.get('total', 0)}**)"
    )

    return batsman_df, bowler_df, extras_summary

# --- Streamlit App Layout ---

st.set_page_config(
    page_title="Live Cricket Scores",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# --- Session State Initialization for Detailed View ---
if 'show_detailed_score' not in st.session_state:
    st.session_state.show_detailed_score = False

def toggle_detailed_score():
    st.session_state.show_detailed_score = not st.session_state.show_detailed_score

st.title("🏏 Live Cricket Match Data")
st.markdown("---")

# --- Main Data Loading ---
data = fetch_live_scores()
processed_data = get_match_data(data)

if data:
    st.info(f"Live data loaded. Last fetched: **{data.get('fetchTimestamp', 'N/A')}**. Click 'Refresh' to fetch new data.")

if not processed_data:
    st.error("Failed to load or process live cricket data.")
    st.stop() 


# --- Match Selection Dropdowns ---
match_types = sorted(list(processed_data.keys()))
col1, col2, col3 = st.columns(3)

with col1:
    selected_match_type = st.selectbox(
        "**1. Select Match Type**:",
        options=match_types,
        index=0 if match_types else None,
        key='match_type'
    )

series_options = []
if selected_match_type and processed_data.get(selected_match_type):
    series_options = sorted(list(processed_data[selected_match_type].keys()))

with col2:
    selected_series_name = st.selectbox(
        "**2. Select Series Name**:",
        options=series_options,
        index=0 if series_options else None,
        key='series_name'
    )

selected_match_details = None
if selected_series_name:
    matches_in_series = processed_data[selected_match_type][selected_series_name]
    match_display_names = [match['match_display_name'] for match in matches_in_series]

    with col3:
        selected_match_name = st.selectbox(
            "**3. Select Match** (Team 1 vs Team 2):",
            options=match_display_names,
            index=0 if match_display_names else None,
            key='match_name'
        )
        selected_match_details = next(
            (m for m in matches_in_series if m['match_display_name'] == selected_match_name), 
            None
        )

# Reset detailed scorecard view if the match selection changes
if st.session_state.get('last_match_id') != selected_match_details.get('matchId') if selected_match_details else None:
    st.session_state.show_detailed_score = False
    st.session_state.last_match_id = selected_match_details.get('matchId') if selected_match_details else None


# --- Control Buttons ---
cols_buttons = st.columns([1, 4])
with cols_buttons[0]:
    if st.button("Refresh"):
        st.cache_data.clear() 
        st.rerun()

st.markdown("---")

# --- Display Summary Details ---
st.header("Selected Match Summary")

if selected_match_details:
    st.write(f"**Match ID:** `{selected_match_details.get('matchId')}`")
    st.write(f"**Match Description:** `{selected_match_details.get('matchDesc')}`")
    st.write(f"**Format:** `{selected_match_details.get('matchFormat')}`")
    st.write(f"**Current Status:** `{selected_match_details.get('status')}`")

    # --- Aggregate Scorecard Section (Always visible) ---
    st.markdown("---")
    st.subheader("Innings Total Scorecard (Runs/Wickets/Overs)")
    
    score_data = selected_match_details.get('match_score_data', {})
    team1_name = selected_match_details['team1_name']
    team2_name = selected_match_details['team2_name']

    tab1, tab2 = st.tabs([f"🏏 {team1_name} Totals", f"🏏 {team2_name} Totals"])

    with tab1:
        df1 = format_score_data(score_data, 'team1Score', team1_name)
        if not df1.empty:
            st.dataframe(df1, use_container_width=True)
        else:
            st.info(f"No aggregate score entries found for {team1_name}.")

    with tab2:
        df2 = format_score_data(score_data, 'team2Score', team2_name)
        if not df2.empty:
            st.dataframe(df2, use_container_width=True)
        else:
            st.info(f"No aggregate score entries found for {team2_name}.")

    # --- Detailed Scorecard Button ---
    if st.button("View Detailed Score", on_click=toggle_detailed_score):
        pass # Button logic handled by on_click, but needed here for Streamlit layout placement

    # --- Detailed Scorecard Section (Conditional on Button Click) ---
    if st.session_state.show_detailed_score and selected_match_details:
        
        match_id = selected_match_details.get('matchId')
        
        # Clear detailed data cache on display, forcing a new API call (manual refresh)
        fetch_detailed_scorecard.clear() 
        detailed_data = fetch_detailed_scorecard(match_id)
        
        if detailed_data and detailed_data.get('scorecard'):
            st.markdown("---")
            st.header("Detailed Innings Scorecard 📊")
            
            for innings in detailed_data['scorecard']:
                innings_id = innings.get('inningsid')
                team_name = innings.get('batteamname', f"Team {innings_id}")
                match_format = selected_match_details.get('matchFormat', 'Unknown')
                
                batsman_df, bowler_df, extras_summary = format_detailed_innings(
                    innings, innings_id, match_format
                )

                st.subheader(f"Innings {innings_id}: {team_name}")
                st.caption(f"Total: **{innings.get('score')}/{innings.get('wickets')}** in {innings.get('overs')} overs | Run Rate: {innings.get('runrate')}")

                bat_tab, bowl_tab = st.tabs([f"Batting ({team_name})", "Bowling"])

                with bat_tab:
                    st.markdown("##### Batsmen Score")
                    st.dataframe(batsman_df, use_container_width=True)
                    st.markdown(f"**Extras:** {extras_summary}")

                with bowl_tab:
                    st.markdown("##### Bowlers Performance")
                    st.dataframe(bowler_df, use_container_width=True)

        else:
            st.error("Could not load detailed scorecard. Check for errors above or try refreshing the data.")
else:
    st.warning("Please make selections in all three dropdowns to see match details.")
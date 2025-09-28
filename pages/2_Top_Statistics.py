import streamlit as st
import requests
import pandas as pd
import json

# --- Configuration ---
RAPIDAPI_KEY = "7b877a6fe0msh85e75fa50ed7055p1e2cc7jsn0fe6c740138d"
RAPIDAPI_HOST = "cricbuzz-cricket.p.rapidapi.com"
HEADERS = {
    "x-rapidapi-key": RAPIDAPI_KEY,
    "x-rapidapi-host": RAPIDAPI_HOST
}

# --- API Functions ---
@st.cache_data(show_spinner=False)
def search_player(player_name):
    if len(player_name) < 3: return None
    url = "https://cricbuzz-cricket.p.rapidapi.com/stats/v1/player/search"
    querystring = {"plrN": player_name}
    try:
        response = requests.get(url, headers=HEADERS, params=querystring, timeout=10); response.raise_for_status() 
        return response.json().get("player")
    except requests.exceptions.RequestException as e: st.error(f"An error occurred while searching: {e}"); return None

@st.cache_data(show_spinner=False)
def fetch_player_career(player_id):
    url = f"https://cricbuzz-cricket.p.rapidapi.com/stats/v1/player/{player_id}/career"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10); response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e: st.error(f"An error occurred while fetching career details: {e}"); return None

@st.cache_data(show_spinner=False)
def fetch_player_stats(player_id, stat_type):
    url = f"https://cricbuzz-cricket.p.rapidapi.com/stats/v1/player/{player_id}/{stat_type}"
    try:
        response = requests.get(url, headers=HEADERS, timeout=10); response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e: st.error(f"An error occurred while fetching {stat_type} statistics: {e}"); return None

@st.cache_data(show_spinner=False)
def fetch_rankings(category, format_type, is_women):
    if category == 'teams':
        base_url_path = "teams"; is_women = False 
    else:
        base_url_path = category 

    url = f"https://cricbuzz-cricket.p.rapidapi.com/stats/v1/rankings/{base_url_path}"
    querystring = {"formatType": format_type}
    if is_women:
        querystring["isWomen"] = "1" 

    try:
        response = requests.get(url, headers=HEADERS, params=querystring, timeout=10); response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e: return None

# --- Data Display and Formatting Functions ---
def format_stats_data(stats_data):
    if not stats_data or "headers" not in stats_data or "values" not in stats_data: return None
    columns = stats_data["headers"]
    data_rows = [item["values"] for item in stats_data["values"]]
    df = pd.DataFrame(data_rows, columns=columns)
    df.rename(columns={'ROWHEADER': 'Statistic'}, inplace=True)
    df.set_index('Statistic', inplace=True)
    return df

def display_career_details(career_data):
    st.subheader("Debut & Last Played Matches")
    if career_data and "values" in career_data:
        career_list = []
        for career in career_data["values"]:
            career_list.append({
                "Format": career.get("name", "N/A").upper(),
                "Debut": career.get("debut", "Not played"),
                "Last Played": career.get("lastPlayed", "Not played")
            })
        df = pd.DataFrame(career_list)
        df.set_index("Format", inplace=True)
        st.dataframe(df, use_container_width=True)

def display_rankings(rankings_data, category):
    if not rankings_data or "rank" not in rankings_data:
        st.warning("No ranking data found for this selection."); return

    data_list = []
    
    if category == 'teams':
        for item in rankings_data['rank']:
            data_list.append({
                "Rank": item.get('rank'), "Team": item.get('name'), "Rating": item.get('rating'),
                "Matches": item.get('matches'), "Points": item.get('points'), "Last Updated": item.get('lastUpdatedOn')
            })
        df = pd.DataFrame(data_list); df.set_index('Rank', inplace=True)
        st.dataframe(df, use_container_width=True)
        
    else:
        for item in rankings_data['rank']:
            data_list.append({
                "Rank": item.get('rank'), "Name": item.get('name'), "Country": item.get('country'),
                "Rating": item.get('rating'), "Points": item.get('points'), "Trend": item.get('trend'), "id": item.get('id')
            })
        
        df = pd.DataFrame(data_list); df.set_index('Rank', inplace=True)
        st.session_state['ranked_players_df'] = df
        st.session_state['ranked_players_map'] = {
            f"{row['Name']} ({row['Country']})": row['id'] for index, row in df.iterrows()
        }
        
        st.dataframe(df.drop(columns=['id']), use_container_width=True)
        
        st.markdown("---")
        ranked_player_names = list(st.session_state['ranked_players_map'].keys())
        st.session_state['selected_ranked_player'] = st.selectbox(
            "Select a player from the rank to view career details:", 
            options=["Select a player..."] + ranked_player_names, key="ranked_player_select"
        )
        

# --- Main Streamlit Application ---
def main():
    st.set_page_config(page_title="Cricket Career Finder", layout="wide")
    st.title("🏏 Cricket Player & Ranking Finder")

    # --- Mode Selection Buttons ---
    col_mode1, col_mode2 = st.columns(2)
    if col_mode1.button("🔍 Search Player by Name", type="primary", use_container_width=True):
        st.session_state['mode'] = 'search'; st.session_state['selected_ranked_player'] = "Select a player..."; st.rerun()

    if col_mode2.button("🏆 View Top Ranked Players", type="secondary", use_container_width=True):
        st.session_state['mode'] = 'rankings'; st.session_state['player_names_map'] = {}; st.rerun()

    st.divider()

    # =================================================================
    #                     MODE 1: PLAYER SEARCH
    # =================================================================
    if st.session_state['mode'] == 'search':
        st.subheader("Search Player by Name")
        player_input = st.text_input("Player Name (e.g., Virat, Smith)", key="player_search").strip()
        search_button = st.button("Search Players", disabled=len(player_input) < 3)

        if search_button or (len(player_input) >= 3 and st.session_state.get('search_trigger')):
            with st.spinner(f"Searching for players named '{player_input}'..."):
                player_data = search_player(player_input)
            if player_data:
                st.session_state['search_results'] = player_data
                player_names_map = {f"{p['name']} ({p['teamName']}) ID: {p['id']}": p['id'] for p in player_data}
                st.session_state['player_names_map'] = player_names_map
            else:
                st.session_state['search_results'] = None; st.session_state['player_names_map'] = {}
                st.warning(f"No players found matching '{player_input}'.")

        if 'player_names_map' in st.session_state and st.session_state['player_names_map']:
            st.subheader("Select Player")
            player_names = list(st.session_state['player_names_map'].keys())
            selected_name = st.selectbox("Choose a player to view details:", options=player_names, key="player_select_box")
            selected_id = st.session_state['player_names_map'].get(selected_name)
            st.session_state['display_batting'] = False; st.session_state['display_bowling'] = False

# =================================================================
    #                     MODE 2: RANKINGS SEARCH
    # =================================================================
    elif st.session_state['mode'] == 'rankings':
        st.subheader("ICC Rankings Selection")
        
        col_rank1, col_rank2, col_rank3, col_rank4 = st.columns([1, 1, 1, 0.5])
        
        gender = col_rank1.selectbox("Gender", ["Men", "Women"], key='rank_gender')
        
        # --- FIX APPLIED HERE ---
        # The options displayed in the dropdown are now capitalized.
        format_options = ["TEST", "ODI", "T20"]
        if gender == "Women":
            format_options = ["TEST", "T20"]
            
        # The selected value (e.g., "TEST") is stored, but we convert it back 
        # to lowercase ("test") for the API call below.
        format_display = col_rank2.selectbox("Format", format_options, key='rank_format_display')
        format_type = format_display.lower() # Convert back to lowercase for the API call
        # ------------------------
        
        category = col_rank3.selectbox(
            "Category", 
            ["Batsmen", "Bowlers", "Allrounders", "Teams"], key='rank_category'
        ).lower()
        
        fetch_rank_button = col_rank4.button("Fetch Ranks", use_container_width=True)

        if fetch_rank_button:
            with st.spinner(f"Fetching {gender} {format_display} {category} rankings..."):
                is_women = (gender == "Women")
                rankings_data = fetch_rankings(category, format_type, is_women) # Use the lowercase format_type
                
                st.session_state['current_rankings_data'] = rankings_data
                st.session_state['current_rankings_category'] = category
                
                st.session_state['display_batting'] = False; st.session_state['display_bowling'] = False
        
        # Display Rankings Table
        if st.session_state.get('current_rankings_data'):
            # Use the format_display variable for the header (which is capitalized)
            st.markdown(f"### Top {gender} {format_display} {st.session_state['current_rankings_category'].capitalize()} Rankings")
            display_rankings(st.session_state['current_rankings_data'], st.session_state['current_rankings_category'])
        else:
            st.info("👆 Select the ranking parameters and click **'Fetch Ranks'** to view the top players.")




    # =================================================================
    #         PLAYER DETAILS SECTION (SHARED BY BOTH MODES)
    # =================================================================
    
    final_selected_id = None; final_selected_name = None

    if st.session_state['mode'] == 'rankings' and st.session_state.get('selected_ranked_player') not in ["Select a player...", None]:
        final_selected_id = st.session_state['ranked_players_map'].get(st.session_state['selected_ranked_player'])
        final_selected_name = st.session_state['selected_ranked_player']
    
    elif st.session_state['mode'] == 'search' and 'player_select_box' in st.session_state and st.session_state.get('player_names_map'):
        search_selection = st.session_state['player_select_box']
        final_selected_id = st.session_state['player_names_map'].get(search_selection)
        final_selected_name = search_selection

    if final_selected_id:
        st.divider()
        st.markdown(f"## 👤 {final_selected_name.split(' (')[0]} Career Summary")
        
        with st.spinner(f"Fetching career history for {final_selected_name.split(' (')[0]}..."):
            career_data = fetch_player_career(final_selected_id)
        
        if career_data:
            if st.session_state['mode'] == 'rankings' and st.session_state.get('current_rankings_data'):
                 player_info_list = st.session_state['current_rankings_data'].get('rank', [])
                 player_info = next((p for p in player_info_list if p.get('id') == final_selected_id), {})
                 
                 col1, col2, col3 = st.columns(3)
                 col1.metric("Country", player_info.get("country", "N/A"))
                 col2.metric("Rank", player_info.get("rank", "N/A"))
                 col3.metric("Player ID", final_selected_id)

            elif st.session_state['mode'] == 'search' and st.session_state.get('search_results'): 
                player_info = next((p for p in st.session_state.get('search_results', []) if p['id'] == final_selected_id), {})
                col1, col2, col3 = st.columns(3)
                col1.metric("Country/Team", player_info.get("teamName", "N/A"))
                col2.metric("Date of Birth", player_info.get("dob", "N/A"))
                col3.metric("Player ID", final_selected_id)


            display_career_details(career_data)
            
            st.divider()
            st.subheader("Detailed Statistics")
            
            col_bat, col_bowl = st.columns(2)

            if col_bat.button("View Batting Statistics 🏏", use_container_width=True, key='view_bat_stats'):
                st.session_state['display_batting'] = True; st.session_state['display_bowling'] = False 
            
            if col_bowl.button("View Bowling Statistics ⚾", use_container_width=True, key='view_bowl_stats'):
                st.session_state['display_bowling'] = True; st.session_state['display_batting'] = False 
                
            if st.session_state.get('display_batting'):
                st.markdown("### Batting Stats")
                with st.spinner("Loading Batting Statistics..."):
                    batting_data = fetch_player_stats(final_selected_id, 'batting')
                    batting_df = format_stats_data(batting_data)
                    if batting_df is not None:
                        st.dataframe(batting_df, use_container_width=True)
                    else: st.info("Batting statistics are not available for this player.")

            if st.session_state.get('display_bowling'):
                st.markdown("### Bowling Stats")
                with st.spinner("Loading Bowling Statistics..."):
                    bowling_data = fetch_player_stats(final_selected_id, 'bowling')
                    bowling_df = format_stats_data(bowling_data)
                    if bowling_df is not None:
                        st.dataframe(bowling_df, use_container_width=True)
                    else: st.info("Bowling statistics are not available for this player.")

    
# --- Run App ---
if __name__ == "__main__":
    # Ensure necessary state variables are initialized
    if 'mode' not in st.session_state: st.session_state['mode'] = 'search'
    if 'player_names_map' not in st.session_state: st.session_state['player_names_map'] = {}
    if 'search_results' not in st.session_state: st.session_state['search_results'] = None
    if 'display_batting' not in st.session_state: st.session_state['display_batting'] = False
    if 'display_bowling' not in st.session_state: st.session_state['display_bowling'] = False
    
    if 'current_rankings_data' not in st.session_state: st.session_state['current_rankings_data'] = None
    if 'current_rankings_category' not in st.session_state: st.session_state['current_rankings_category'] = ""
    if 'selected_ranked_player' not in st.session_state: st.session_state['selected_ranked_player'] = "Select a player..."
        
    main()
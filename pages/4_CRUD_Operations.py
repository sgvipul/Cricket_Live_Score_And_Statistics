# crud_manager.py
import streamlit as st
import pandas as pd
import os
import sys
import psycopg2.errors
from psycopg2 import sql


current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.append(project_root)



try:
    from utils.db_connection import connect_to_postgres
except ImportError:
    st.error("Error: Could not import 'connect_to_postgres' from utils.db_connection.")
    st.stop()


# --- 2. GLOBAL UTILITY FUNCTIONS ---

def execute_db_command(query, data=None, fetch_mode='none'):
    """Executes a SQL command (INSERT/UPDATE/DELETE) or query (SELECT)."""
    conn = None
    result = None
    try:
        conn = connect_to_postgres()
        if not conn:
            return None

        cur = conn.cursor()
        cur.execute(query, data)

        if fetch_mode == 'all':
            result = cur.fetchall()
            col_names = [desc[0] for desc in cur.description]
            result = pd.DataFrame(result, columns=col_names)
        
        conn.commit()
        cur.close()

    except psycopg2.Error as e:
        st.error(f"Database Error: {e}")
        if conn:
            conn.rollback()
    except Exception as e:
        st.error(f"An unexpected error occurred: {e}")
    finally:
        if conn:
            conn.close()
    return result

def get_lookup_data(table, id_col, name_col):
    """Fetches key-value pairs for dropdowns."""
    query = sql.SQL("SELECT {}::text, {} FROM {} ORDER BY 2;").format(
        sql.Identifier(id_col),
        sql.Identifier(name_col),
        sql.Identifier(table)
    )
    df = execute_db_command(query, fetch_mode='all')
    if df is not None and not df.empty:
        # Create a dictionary {name: id} and a list of names
        name_to_id = dict(zip(df[name_col], df[id_col]))
        return list(df[name_col]), name_to_id
    return [], {}


# --- 3. PLAYER CRUD LOGIC ---

def upsert_player(player_data):
    """Inserts a new player or updates an existing one (UPSERT)."""
    query = """
    INSERT INTO players (player_id, full_name, playing_role, batting_style, bowling_style, intl_team) 
    VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (player_id) DO UPDATE SET
        full_name = EXCLUDED.full_name,
        playing_role = EXCLUDED.playing_role,
        batting_style = EXCLUDED.batting_style,
        bowling_style = EXCLUDED.bowling_style,
        intl_team = EXCLUDED.intl_team;
    """
    execute_db_command(query, tuple(player_data))

def delete_player(player_id):
    """Deletes a player record by ID."""
    query = "DELETE FROM players WHERE player_id = %s;"
    execute_db_command(query, (player_id,))

def display_player_crud():
    """UI for Player CRUD operations."""
    st.header("Player Details Management")
    st.markdown("Use the form below to **Create** a new player or **Update** an existing player (using Player ID).")

    # --- Player Form ---
    with st.form("player_form", clear_on_submit=True):
        st.subheader("Player Details Form (Create/Update)")
        player_id = st.number_input("Player ID (Required for Update/Create):", min_value=1, step=1, key='p_id')
        full_name = st.text_input("Full Name:", key='p_name')
        
        roles = ["Batsman", "Bowler", "All-rounder", "Wicketkeeper"]
        playing_role = st.selectbox("Playing Role:", roles, index=roles.index("Batsman"), key='p_role')
        
        bat_styles = ["Right Handed Bat", "Left Handed Bat"]
        batting_style = st.selectbox("Batting Style:", bat_styles, key='p_bat')
        
        bowl_styles = ["Right-arm fast", "Left-arm orthodox", "Right-arm offbreak", "None"]
        bowling_style = st.selectbox("Bowling Style:", bowl_styles, key='p_bowl')

        intl_team = st.text_input("International Team (e.g., India, Australia):", key='p_intl')
        
        submitted = st.form_submit_button("Save Player (Create/Update)")

        if submitted:
            if player_id and full_name:
                player_data = [player_id, full_name, playing_role, batting_style, bowling_style, intl_team]
                upsert_player(player_data)
                st.success(f"Player ID {player_id} saved successfully.")
            else:
                st.error("Player ID and Full Name are required.")

    st.markdown("---")
    
    # --- Read & Delete Section ---
    st.subheader("Existing Player Records")
    
    # Delete Form
    with st.expander("Delete Player Record", expanded=False):
        with st.form("delete_player_form"):
            delete_id = st.number_input("Player ID to Delete:", min_value=1, step=1, key='p_del_id')
            delete_submitted = st.form_submit_button("Delete Player")
            if delete_submitted:
                if delete_id:
                    delete_player(delete_id)
                    st.warning(f"Player ID {delete_id} deleted.")
                else:
                    st.error("Please enter a valid Player ID to delete.")

    # Read All
    if st.button("Refresh Player List (Read All)", key='p_read_all'):
        df_players = execute_db_command("SELECT player_id, full_name, playing_role, batting_style, bowling_style, intl_team FROM players ORDER BY player_id DESC;", fetch_mode='all')
        if df_players is not None:
            st.dataframe(df_players, use_container_width=True)


# --- 4. MATCH CRUD LOGIC ---

def upsert_match(match_data):
    """Inserts or updates a match record with simplified core fields."""
    query = """
    INSERT INTO matches (match_id, series_id, venue_id, team1_id, team2_id, match_description, match_format, winner_id, toss_winner_id, toss_decision, status_result, win_margin_value, win_margin_type) 
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (match_id) DO UPDATE SET
        match_description = EXCLUDED.match_description,
        match_format = EXCLUDED.match_format,
        team1_id = EXCLUDED.team1_id,
        team2_id = EXCLUDED.team2_id,
        winner_id = EXCLUDED.winner_id,
        toss_winner_id = EXCLUDED.toss_winner_id,
        toss_decision = EXCLUDED.toss_decision,
        status_result = EXCLUDED.status_result,
        win_margin_value = EXCLUDED.win_margin_value,
        win_margin_type = EXCLUDED.win_margin_type;
    """
    execute_db_command(query, tuple(match_data))

def delete_match(match_id):
    """Deletes a match record by ID."""
    query = "DELETE FROM matches WHERE match_id = %s;"
    execute_db_command(query, (match_id,))


def display_match_crud():
    """UI for Match CRUD operations."""
    st.header("Match Details Management")
    st.markdown("Use this form to **Create** a core match entry or **Update** existing match results.")

    # Fetch lookup data for dropdowns
    team_names, team_map = get_lookup_data('teams', 'team_id', 'team_name')
    series_names, series_map = get_lookup_data('series', 'series_id', 'series_name')
    venue_names, venue_map = get_lookup_data('venues', 'venue_id', 'venue_ground')

    if not team_names:
        st.error("Cannot load Team data. Please ensure the 'teams' table is populated.")
        return

    with st.form("match_form", clear_on_submit=True):
        st.subheader("Match Core Details (Create/Update)")
        match_id = st.number_input("Match ID (Required):", min_value=1, step=1, key='m_id')
        
        col_s, col_v = st.columns(2)
        with col_s:
            # We assume a default series and venue are sufficient for simplified CRUD
            series_name = st.selectbox("Series (Assumed FK):", series_names, key='m_series')
        with col_v:
            venue_name = st.selectbox("Venue (Assumed FK):", venue_names, key='m_venue')

        match_desc = st.text_input("Match Description (e.g., Final, 1st Test):", key='m_desc')
        match_format = st.selectbox("Match Format:", ["T20", "ODI", "TEST"], key='m_format')

        st.subheader("Team and Result")
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            team1_name = st.selectbox("Team 1:", team_names, key='m_t1')
        with col_t2:
            team2_name = st.selectbox("Team 2:", team_names, index=1, key='m_t2')
        
        winner_name = st.selectbox("Winner:", ["---"] + team_names, key='m_winner')
        toss_winner_name = st.selectbox("Toss Winner:", ["---"] + team_names, key='m_toss_winner')
        toss_decision = st.selectbox("Toss Decision:", ["bat", "bowl"], key='m_toss_dec')
        
        status_result = st.text_area("Status Result (Full Text):", "Team X won by Y runs/wickets", key='m_status')
        
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            win_margin_value = st.number_input("Win Margin Value:", min_value=0, step=1, key='m_margin_val')
        with col_m2:
            win_margin_type = st.selectbox("Win Margin Type:", ["runs", "wickets", "innings"], key='m_margin_type')

        submitted = st.form_submit_button("Save Match (Create/Update)")

        if submitted:
            if match_id and team1_name and team2_name:
                try:
                    # Map selected names back to IDs
                    series_id = series_map.get(series_name)
                    venue_id = venue_map.get(venue_name)
                    team1_id = team_map.get(team1_name)
                    team2_id = team_map.get(team2_name)
                    winner_id = team_map.get(winner_name) if winner_name != "---" else None
                    toss_winner_id = team_map.get(toss_winner_name) if toss_winner_name != "---" else None

                    match_data = [
                        match_id, series_id, venue_id, team1_id, team2_id, 
                        match_desc, match_format, winner_id, toss_winner_id, 
                        toss_decision, status_result, win_margin_value, win_margin_type
                    ]
                    upsert_match(match_data)
                    st.success(f"Match ID {match_id} saved/updated successfully.")
                except Exception as e:
                    st.error(f"Error preparing data for save: {e}")
            else:
                st.error("Match ID, Team 1, and Team 2 are required fields.")

    st.markdown("---")

    # --- Read & Delete Section ---
    st.subheader("Existing Match Records (Core Fields)")
    
    # Delete Form
    with st.expander("Delete Match Record", expanded=False):
        with st.form("delete_match_form"):
            delete_id = st.number_input("Match ID to Delete:", min_value=1, step=1, key='m_del_id')
            delete_submitted = st.form_submit_button("Delete Match")
            if delete_submitted:
                if delete_id:
                    delete_match(delete_id)
                    st.warning(f"Match ID {delete_id} deleted.")
                else:
                    st.error("Please enter a valid Match ID to delete.")

    # Read All
    if st.button("Refresh Match List (Read All)", key='m_read_all'):
        query = """
        SELECT m.match_id, m.match_description, t1.team_sname AS T1, t2.team_sname AS T2, 
               tw.team_sname AS Winner, m.match_format
        FROM matches m
        INNER JOIN teams t1 ON m.team1_id = t1.team_id
        INNER JOIN teams t2 ON m.team2_id = t2.team_id
        LEFT JOIN teams tw ON m.winner_id = tw.team_id
        ORDER BY m.match_id DESC;
        """
        df_matches = execute_db_command(query, fetch_mode='all')
        if df_matches is not None:
            st.dataframe(df_matches, use_container_width=True)


# --- 5. MAIN APP LAYOUT ---

def main_app_layout():
    st.set_page_config(layout="wide", page_title="Cricket Database CRUD Manager")
    st.title("🗄️ Cricket Database CRUD Manager")

    # Use st.tabs for separation
    tab_player, tab_match = st.tabs(["👤 Player Details", "🏟️ Match Details (Core)"])
    
    with tab_player:
        display_player_crud()

    with tab_match:
        display_match_crud()

if __name__ == "__main__":
    main_app_layout()

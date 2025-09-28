# load_player_metadata.py
import os
import sys
import requests
import time
from psycopg2 import sql, extras

# --- START: PATH FIX FOR RELATIVE IMPORTS ---
# This block ensures the 'utils' module can be found regardless of execution location.
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.append(project_root)
# --- END: PATH FIX ---

from utils.db_connection import connect_to_postgres
from psycopg2 import sql, extras

# --- API Details ---
API_HEADERS = {
    "x-rapidapi-key": "cf067e1068msh801fdbd4f3591f2p1c7b76jsn3223fff93f09",
    "x-rapidapi-host": "cricbuzz-cricket.p.rapidapi.com"
}
SCORECARD_BASE_URL = "https://cricbuzz-cricket.p.rapidapi.com/mcenter/v1/"
PLAYER_STATS_BASE_URL = "https://cricbuzz-cricket.p.rapidapi.com/stats/v1/player/"
# UPDATED: Changed from /scard to /hscard
SCORECARD_SUFFIX = "/hscard"

ENRICHMENT_COLUMNS = ['playing_role', 'batting_style', 'bowling_style', 'intl_team']

# --- SQL Definitions ---

def get_add_column_sql(column_name, data_type="TEXT"):
    """Generates ALTER TABLE SQL safely to add new metadata columns."""
    return f"""
    DO $$ BEGIN
        BEGIN
            ALTER TABLE players ADD COLUMN {column_name} {data_type};
        EXCEPTION
            WHEN duplicate_column THEN RAISE NOTICE 'Column {column_name} already exists.';
        END;
    END $$;
    """

def execute_api_call(url, player_id=None, match_id=None):
    """Handles API requests with exponential backoff."""
    max_retries = 3
    delay = 1
    identifier = f"Match ID {match_id}" if match_id else f"Player ID {player_id}"
    
    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=API_HEADERS, timeout=10)
            response.raise_for_status()
            
            # Check for non-JSON or empty response body before parsing
            if not response.text.strip():
                print(f"API Error for {identifier}: Empty response body.")
                return None
            
            return response.json()
        except requests.exceptions.RequestException as e:
            if attempt < max_retries - 1:
                time.sleep(delay)
                delay *= 2
            else:
                print(f"API Error for {identifier}: Max retries reached. Skipping.")
                print(f"Details: {e}") # Log the error details
                return None


def get_match_ids_from_db(conn):
    """Retrieves all match_id from the 'matches' table."""
    cur = conn.cursor()
    cur.execute("SELECT match_id FROM matches;")
    match_ids = [row[0] for row in cur.fetchall()]
    cur.close()
    return match_ids


def get_all_player_ids_from_db(conn):
    """
    Retrieves all player_id from the 'players' table that are missing 
    a 'playing_role' (used as a proxy for "needs enrichment").
    """
    cur = conn.cursor()
    cur.execute("SELECT player_id FROM players WHERE playing_role IS NULL;")
    player_ids = [row[0] for row in cur.fetchall()]
    cur.close()
    return player_ids


def check_and_add_columns(conn):
    """Ensures the necessary player detail columns exist."""
    print("--- Checking and Adding Player Metadata Columns ---")
    try:
        cur = conn.cursor()
        for column in ENRICHMENT_COLUMNS:
            sql_command = get_add_column_sql(column)
            cur.execute(sql_command)
        conn.commit()
        cur.close()
        print("Required columns are present in the 'players' table.")
    except Exception as e:
        print(f"Error during column check/addition: {e}")
        conn.rollback()
        raise


def extract_player_data(data_dict, id_key, name_key, is_captain=False, is_keeper=False):
    """Helper to safely extract player ID, name, captain status, and keeper status."""
    player_id = data_dict.get(id_key)
    if player_id:
        return {
            'player_id': player_id, 
            'full_name': data_dict.get(name_key), 
            'nickname': None, 
            'is_captain': data_dict.get('isCaptain', is_captain), 
            'is_keeper': data_dict.get('isKeeper', is_keeper)
        }
    return None

def discover_and_insert_players(conn):
    """
    Iterates through all matches, scrapes player IDs from scorecards, and inserts/updates
    basic player data into the 'players' table.
    """
    match_ids = get_match_ids_from_db(conn)
    # CRITICAL FIX: Use a dictionary keyed by player_id to enforce uniqueness before insertion.
    players_dict = {} 
    
    print(f"\n--- Discovering Unique Player IDs from {len(match_ids)} Matches ---")
    
    if not match_ids:
        print("Error: 'matches' table appears empty. Cannot proceed with discovery.")
        return 0

    for idx, match_id in enumerate(match_ids):
        scorecard_url = f"{SCORECARD_BASE_URL}{match_id}{SCORECARD_SUFFIX}"
        scorecard = execute_api_call(scorecard_url, match_id=match_id)
        
        if not scorecard:
            continue

        players_found_in_match = 0
        
        # Check for both possible scorecard keys (scoreCard or scorecard)
        innings_list = scorecard.get('scoreCard') or scorecard.get('scorecard')
        
        if not innings_list:
            print(f"Warning: Scorecard API for Match ID {match_id} contained data but no 'scoreCard' structure.")
            continue

        # --- PHASE 1: Extract from Scorecard Innings ---
        for innings in innings_list:
            
            bat_team_details = innings.get('batTeamDetails', {})
            bowl_team_details = innings.get('bowlTeamDetails', {})

            # 1a. Detailed Batting (keys: batId, batName)
            batsmen_data = bat_team_details.get('batsmenData', {})
            for bat_data in batsmen_data.values():
                player_data = extract_player_data(bat_data, 'batId', 'batName')
                if player_data:
                    players_dict[player_data['player_id']] = player_data
                    players_found_in_match += 1
            
            # 2a. Detailed Bowling (keys: bowlerId, bowlName)
            bowlers_data = bowl_team_details.get('bowlersData', {})
            for bowl_data in bowlers_data.values():
                player_data = extract_player_data(bowl_data, 'bowlerId', 'bowlName')
                if player_data:
                    players_dict[player_data['player_id']] = player_data
                    players_found_in_match += 1

            # 1b. Fallback for simpler Batting structure (keys: id, name)
            if not batsmen_data:
                simple_batsmen_list = innings.get('batsman', [])
                for bat_data in simple_batsmen_list:
                    player_data = extract_player_data(bat_data, 'id', 'name')
                    if player_data:
                        players_dict[player_data['player_id']] = player_data
                        players_found_in_match += 1

            # 2b. Fallback for simpler Bowling structure (keys: id, name)
            if not bowlers_data:
                simple_bowlers_list = innings.get('bowler', [])
                for bowl_data in simple_bowlers_list:
                    player_data = extract_player_data(bowl_data, 'id', 'name')
                    if player_data:
                        players_dict[player_data['player_id']] = player_data
                        players_found_in_match += 1
        
        # --- PHASE 2: Extract from Match Header (for POTM/POT Series) ---
        match_header = scorecard.get('matchHeader', {})
        
        for player_list_key in ['playersOfTheMatch', 'playersOfTheSeries']:
            for player_data_source in match_header.get(player_list_key, []):
                # Using 'id' and 'fullName' from matchHeader
                player_data = extract_player_data(player_data_source, 'id', 'fullName')
                if player_data:
                    players_dict[player_data['player_id']] = player_data
                    players_found_in_match += 1
        
        # Verbose logging
        if players_found_in_match > 0:
             print(f"Match {match_id}: Extracted {players_found_in_match} unique player entries.")
        else:
             print(f"Warning: Scorecard API for Match ID {match_id} checked all known structures but yielded 0 players.")


    if players_dict:
        # Convert the dictionary values back into a list of tuples for psycopg2.extras.execute_values
        players_to_insert = [
            (p['player_id'], p['full_name'], p['nickname'], p['is_captain'], p['is_keeper'])
            for p in players_dict.values()
        ]
        
        cur = conn.cursor()
        print(f"\nInserting/Updating {len(players_to_insert)} unique player records in DB...")
        
        insert_players = """
        INSERT INTO players (player_id, full_name, nickname, is_captain, is_keeper) 
        VALUES %s 
        ON CONFLICT (player_id) DO UPDATE SET
            full_name = EXCLUDED.full_name,
            nickname = COALESCE(EXCLUDED.nickname, players.nickname),
            is_captain = EXCLUDED.is_captain,
            is_keeper = EXCLUDED.is_keeper;
        """
        extras.execute_values(cur, insert_players, players_to_insert)
        conn.commit()
        cur.close()
        print(f"Initial list of {len(players_to_insert)} player IDs loaded/updated successfully.")
        return len(players_to_insert)
    else:
        print("No new player IDs were extracted from the scorecards.")
        return 0


def enrich_player_details_in_db(conn):
    """
    Fetches missing details (role, style, team) for all players via API
    and updates the 'players' table.
    """
    player_ids_to_enrich = get_all_player_ids_from_db(conn)
    
    print(f"\n--- Starting Player Enrichment for {len(player_ids_to_enrich)} Players ---")
    
    updated_count = 0
    cur = conn.cursor()
    for idx, player_id in enumerate(player_ids_to_enrich):
        # Print status update
        if (idx + 1) % 10 == 0 or idx == len(player_ids_to_enrich):
            print(f"Processing player {idx + 1}/{len(player_ids_to_enrich)} (ID: {player_id})...")

        details = execute_api_call(f"{PLAYER_STATS_BASE_URL}{player_id}", player_id=player_id)
        
        if details and details.get('role'):
            update_sql = """
            UPDATE players SET
                playing_role = %s,
                batting_style = %s,
                bowling_style = %s,
                intl_team = %s,
                full_name = COALESCE(%s, full_name),
                nickname = COALESCE(%s, nickname)
            WHERE player_id = %s;
            """
            cur.execute(update_sql, (
                details.get('role'),
                details.get('bat'),
                details.get('bowl'),
                details.get('intlTeam'),
                details.get('name'), 
                details.get('nickName'),
                player_id
            ))
            updated_count += 1
            
    conn.commit()
    cur.close()
    print(f"\nPlayer enrichment phase complete: Updated {updated_count} player records.")


def main():
    """Main function to run the full player metadata pipeline."""
    print("--- Starting Full Player Metadata Loader ---")
    conn = None
    try:
        conn = connect_to_postgres()
        
        # Step 1: Prepare the table
        check_and_add_columns(conn)
        
        # Step 2: Discover new player IDs from match scorecards
        discover_and_insert_players(conn)

        # Step 3: Enrich all players missing metadata
        enrich_player_details_in_db(conn)
        
    except Exception as e:
        print(f"\nFATAL PIPELINE ERROR: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()
            print("Database connection closed.")


if __name__ == '__main__':
    main()

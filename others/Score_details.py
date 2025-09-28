# load_match_details.py
import os
import sys
import requests
import json
from datetime import datetime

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
BASE_URL = "https://cricbuzz-cricket.p.rapidapi.com/mcenter/v1/"
SCORECARD_SUFFIX = "/scard"
HEADERS = {
    "x-rapidapi-key": "411a241f45msh9037a08daea73edp10cf4cjsn62b58c524cd4",
    "x-rapidapi-host": "cricbuzz-cricket.p.rapidapi.com"
}


# --- SQL Table Definitions (Normalized Schema) ---

# Table 1: Players (Dimension Table)
CREATE_PLAYERS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS players (
    player_id INT PRIMARY KEY,
    full_name TEXT NOT NULL,
    nickname TEXT,
    is_captain BOOLEAN,
    is_keeper BOOLEAN
);
"""

# Table 2: Batting Scores (Fact Table)
CREATE_BATTING_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS batting_scores (
    match_id BIGINT REFERENCES matches(match_id),
    innings_id INT NOT NULL,
    player_id INT REFERENCES players(player_id),
    
    runs INT,
    balls INT,
    fours INT,
    sixes INT,
    strike_rate TEXT, -- Storing as TEXT since API provides strings like "154.55"
    out_description TEXT,

    PRIMARY KEY (match_id, innings_id, player_id)
);
"""

# Table 3: Bowling Scores (Fact Table)
CREATE_BOWLING_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS bowling_scores (
    match_id BIGINT REFERENCES matches(match_id),
    innings_id INT NOT NULL,
    player_id INT REFERENCES players(player_id),
    
    overs TEXT,      -- Storing as TEXT (e.g., "3.5" for 3 overs, 5 balls)
    maidens INT,
    runs INT,
    wickets INT,
    economy TEXT,    -- Storing as TEXT (e.g., "7.2")
    dots INT,
    balls_bowled INT,

    PRIMARY KEY (match_id, innings_id, player_id)
);
"""


def fetch_api_data(match_id):
    """Fetches scorecard data for a specific match ID with exponential backoff."""
    url = f"{BASE_URL}{match_id}{SCORECARD_SUFFIX}"
    max_retries = 3
    delay = 1

    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Match ID {match_id}: Attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                import time
                time.sleep(delay)
                delay *= 2
            else:
                print(f"Match ID {match_id}: Max retries reached. Skipping.")
                return None


def get_match_ids_from_db():
    """Retrieves all match_id from the 'matches' table."""
    conn = None
    match_ids = []
    try:
        conn = connect_to_postgres()
        cur = conn.cursor()
        cur.execute("SELECT match_id FROM matches;")
        match_ids = [row[0] for row in cur.fetchall()]
        print(f"Successfully retrieved {len(match_ids)} match IDs for processing.")
    except Exception as e:
        print(f"ERROR querying match IDs: {e}")
        return []
    finally:
        if conn:
            conn.close()
    return match_ids


def extract_player_stats(match_id, scorecard_data):
    """
    Extracts data for players, batting, and bowling from the scorecard API response.
    """
    unique_players = set()
    batting_records = []
    bowling_records = []

    for innings in scorecard_data.get('scorecard', []):
        innings_id = innings.get('inningsid')
        
        # --- Extract Batting Details ---
        for b in innings.get('batsman', []):
            player_id = b.get('id')
            if player_id:
                # Add to unique players set
                unique_players.add((
                    player_id, 
                    b.get('name'), 
                    b.get('nickname'), 
                    b.get('iscaptain', False),
                    b.get('iskeeper', False)
                ))
                
                # Add to batting records
                batting_records.append((
                    match_id,
                    innings_id,
                    player_id,
                    b.get('runs'),
                    b.get('balls'),
                    b.get('fours'),
                    b.get('sixes'),
                    b.get('strkrate'),
                    b.get('outdec')
                ))

        # --- Extract Bowling Details ---
        for b in innings.get('bowler', []):
            player_id = b.get('id')
            if player_id:
                # Add to unique players set (will overwrite if batsman/bowler details differ, but player ID is primary key)
                unique_players.add((
                    player_id, 
                    b.get('name'), 
                    b.get('nickname'), 
                    b.get('iscaptain', False),
                    b.get('iskeeper', False)
                ))
                
                # Add to bowling records
                bowling_records.append((
                    match_id,
                    innings_id,
                    player_id,
                    b.get('overs'),
                    b.get('maidens'),
                    b.get('runs'),
                    b.get('wickets'),
                    b.get('economy'),
                    b.get('dots'),
                    b.get('balls')
                ))
                
    return unique_players, batting_records, bowling_records


def load_details_to_db(players_data, batting_data, bowling_data):
    """
    Creates tables and loads all extracted player and score data.
    """
    conn = None
    try:
        conn = connect_to_postgres()
        cur = conn.cursor()

        # 1. Create tables in dependency order
        print("\n--- Creating Player & Score Tables ---")
        cur.execute(CREATE_PLAYERS_TABLE_SQL)
        cur.execute(CREATE_BATTING_TABLE_SQL)
        cur.execute(CREATE_BOWLING_TABLE_SQL)
        conn.commit()
        print("All detail tables created successfully (or already existed).")


        # 2. Load Players (UPSERT: ON CONFLICT DO UPDATE)
        # We update player details in case we get a better/more complete record later.
        if players_data:
            print(f"Inserting {len(players_data)} unique player records...")
            insert_players = """
            INSERT INTO players (player_id, full_name, nickname, is_captain, is_keeper) 
            VALUES %s 
            ON CONFLICT (player_id) 
            DO UPDATE SET 
                full_name = EXCLUDED.full_name, 
                nickname = EXCLUDED.nickname;
            """
            extras.execute_values(cur, insert_players, list(players_data))
        
        # 3. Load Batting Scores
        if batting_data:
            print(f"Inserting {len(batting_data)} batting score records...")
            insert_batting = """
            INSERT INTO batting_scores (match_id, innings_id, player_id, runs, balls, fours, sixes, strike_rate, out_description) 
            VALUES %s 
            ON CONFLICT (match_id, innings_id, player_id) 
            DO UPDATE SET 
                runs = EXCLUDED.runs, balls = EXCLUDED.balls, fours = EXCLUDED.fours, 
                sixes = EXCLUDED.sixes, strike_rate = EXCLUDED.strike_rate, out_description = EXCLUDED.out_description;
            """
            extras.execute_values(cur, insert_batting, batting_data)

        # 4. Load Bowling Scores
        if bowling_data:
            print(f"Inserting {len(bowling_data)} bowling score records...")
            insert_bowling = """
            INSERT INTO bowling_scores (match_id, innings_id, player_id, overs, maidens, runs, wickets, economy, dots, balls_bowled) 
            VALUES %s 
            ON CONFLICT (match_id, innings_id, player_id) 
            DO UPDATE SET 
                overs = EXCLUDED.overs, maidens = EXCLUDED.maidens, runs = EXCLUDED.runs, 
                wickets = EXCLUDED.wickets, economy = EXCLUDED.economy, dots = EXCLUDED.dots, 
                balls_bowled = EXCLUDED.balls_bowled;
            """
            extras.execute_values(cur, insert_bowling, bowling_data)
        
        conn.commit()
        print("All score details loaded successfully.")

    except Exception as e:
        print(f"\nFATAL ERROR during DB operation (load_details_to_db): {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            try:
                cur.close()
            except UnboundLocalError:
                pass
            conn.close()
            print("Database connection closed.")


def main():
    """Main function to orchestrate data fetching, extraction, and loading."""
    print("--- Starting Player and Scorecard Detail Loader ---")
    
    # 1. Get Match IDs from the 'matches' table
    match_ids = get_match_ids_from_db()
    if not match_ids:
        print("No match IDs found or connection failed. Exiting.")
        return
        
    all_players = set()
    all_batting = []
    all_bowling = []

    # 2. Fetch Scorecard for each Match ID
    for idx, match_id in enumerate(match_ids):
        print(f"[{idx+1}/{len(match_ids)}] Fetching scorecard for Match ID: {match_id}...")
        
        scorecard_data = fetch_api_data(match_id)
        
        if scorecard_data and scorecard_data.get('scorecard'):
            players, batting, bowling = extract_player_stats(match_id, scorecard_data)
            
            # Aggregate data from all matches
            all_players.update(players)
            all_batting.extend(batting)
            all_bowling.extend(bowling)
        else:
            print(f"Match ID {match_id}: No scorecard data found or fetch failed.")

    # 3. Load aggregated data to PostgreSQL
    print(f"\nCollected {len(all_players)} unique players and {len(all_batting) + len(all_bowling)} score records.")
    load_details_to_db(all_players, all_batting, all_bowling)
    
    print("\n--- Player and Scorecard Detail Loader Complete ---")


if __name__ == '__main__':
    main()

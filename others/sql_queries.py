# load_normalized_data.py
import os
import sys
import requests
import json
from datetime import datetime

# --- START: PATH FIX FOR RELATIVE IMPORTS ---
# This block ensures the 'utils' module can be found when the script is run from a subdirectory.
current_dir = os.path.dirname(os.path.abspath(__file__))
# Go up one level to the project root directory ('cricbuzz_livestats')
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.append(project_root)
# --- END: PATH FIX ---

from utils.db_connection import connect_to_postgres
from psycopg2 import sql, extras

# --- API Details ---
API_URL = "https://cricbuzz-cricket.p.rapidapi.com/matches/v1/recent"
HEADERS = {
    "x-rapidapi-key": "411a241f45msh9037a08daea73edp10cf4cjsn62b58c524cd4",
    "x-rapidapi-host": "cricbuzz-cricket.p.rapidapi.com"
}
MATCH_TYPE_FILTER = "International"


# --- SQL Table Definitions (Normalized Schema) ---

# Table 1: Series (Dimension Table)
CREATE_SERIES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS series (
    series_id INT PRIMARY KEY,
    series_name TEXT NOT NULL,
    start_date_ms BIGINT,
    end_date_ms BIGINT
);
"""

# Table 2: Venues (Dimension Table)
CREATE_VENUES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS venues (
    venue_id INT PRIMARY KEY,
    venue_ground TEXT NOT NULL,
    venue_city TEXT,
    venue_timezone TEXT,
    venue_latitude TEXT,
    venue_longitude TEXT
);
"""

# Table 3: Teams (Dimension Table)
CREATE_TEAMS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS teams (
    team_id INT PRIMARY KEY,
    team_name TEXT NOT NULL,
    team_sname TEXT
);
"""

# Table 4: Matches (Fact Table - uses Foreign Keys)
CREATE_MATCHES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS matches (
    match_id BIGINT PRIMARY KEY,
    
    -- Foreign Keys to dimension tables
    series_id INT REFERENCES series(series_id),
    venue_id INT REFERENCES venues(venue_id),
    team1_id INT REFERENCES teams(team_id),
    team2_id INT REFERENCES teams(team_id),

    -- Match-specific details
    match_description TEXT,
    match_format TEXT,
    state TEXT,
    status_result TEXT,
    status_title TEXT,
    start_date_ms BIGINT,
    end_date_ms BIGINT,
    
    -- Score details (flattened innings)
    t1i1_runs INT, t1i1_wickets INT, t1i1_overs NUMERIC(4,1), t1i1_declared BOOLEAN,
    t2i1_runs INT, t2i1_wickets INT, t2i1_overs NUMERIC(4,1), t2i1_declared BOOLEAN,
    t1i2_runs INT, t1i2_wickets INT, t1i2_overs NUMERIC(4,1), t1i2_followon BOOLEAN,
    t2i2_runs INT, t2i2_wickets INT, t2i2_overs NUMERIC(4,1),
    
    -- Track update time
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""


def fetch_api_data(url, headers):
    """Fetches data from the Cricbuzz API with exponential backoff."""
    max_retries = 3
    delay = 1

    for attempt in range(max_retries):
        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status() # Raise an HTTPError for bad responses (4xx or 5xx)
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                import time
                time.sleep(delay)
                delay *= 2
            else:
                print("Max retries reached. Exiting.")
                return None


def extract_normalized_data(raw_data):
    """
    Extracts and normalizes data into separate structures for insertion into
    the four PostgreSQL tables, filtering only for International matches.
    """
    
    # Data structures to hold unique dimension records (sets of tuples)
    unique_series = set()
    unique_venues = set()
    unique_teams = set()
    
    # Data structure to hold fact records (list of dictionaries)
    match_facts = []

    # 1. Find the International match type block
    international_block = next(
        (block for block in raw_data.get('typeMatches', []) if block.get('matchType') == MATCH_TYPE_FILTER),
        None
    )

    if not international_block:
        print(f"No '{MATCH_TYPE_FILTER}' matches found.")
        return unique_series, unique_venues, unique_teams, match_facts

    print(f"Processing '{MATCH_TYPE_FILTER}' series...")
    
    # 2. Iterate through all series within the International block
    for series_block in international_block.get('seriesMatches', []):
        if 'seriesAdWrapper' not in series_block:
            continue # Skip ad placeholders
        
        wrapper = series_block['seriesAdWrapper']
        series_id = wrapper.get('seriesId')
        series_name = wrapper.get('seriesName')
        series_start_dt = wrapper.get('seriesStartDt')
        series_end_dt = wrapper.get('seriesEndDt')
        
        # Add Series dimension record
        if series_id:
            unique_series.add((series_id, series_name, int(series_start_dt) if series_start_dt else None, int(series_end_dt) if series_end_dt else None))
        
        # 3. Iterate through all matches within the series
        for match_json in wrapper.get('matches', []):
            mi = match_json.get('matchInfo', {})
            ms = match_json.get('matchScore', {})
            
            # Skip if critical match data is missing
            if not mi.get('matchId') or not mi.get('team1') or not mi.get('team2'):
                continue

            # --- A. Extract Venue Data ---
            vi = mi.get('venueInfo', {})
            venue_id = vi.get('id')
            if venue_id:
                unique_venues.add((
                    venue_id,
                    vi.get('ground'),
                    vi.get('city'),
                    vi.get('timezone'),
                    vi.get('latitude'),
                    vi.get('longitude')
                ))

            # --- B. Extract Team Data ---
            team1 = mi.get('team1', {})
            if team1.get('teamId'):
                 unique_teams.add((team1.get('teamId'), team1.get('teamName'), team1.get('teamSName')))

            team2 = mi.get('team2', {})
            if team2.get('teamId'):
                 unique_teams.add((team2.get('teamId'), team2.get('teamName'), team2.get('teamSName')))
            
            
            # --- C. Extract Match Facts (Score Details) ---
            def get_innings_data(team_score, innings_key):
                innings = team_score.get(innings_key, {})
                return {
                    'runs': innings.get('runs'),
                    'wickets': innings.get('wickets'),
                    'overs': innings.get('overs'),
                    'isDeclared': innings.get('isDeclared', False),
                    'isFollowOn': innings.get('isFollowOn', False)
                }
            
            t1_score = ms.get('team1Score', {})
            t2_score = ms.get('team2Score', {})

            i1_t1 = get_innings_data(t1_score, 'inngs1')
            i2_t1 = get_innings_data(t1_score, 'inngs2')
            i1_t2 = get_innings_data(t2_score, 'inngs1')
            i2_t2 = get_innings_data(t2_score, 'inngs2')
            
            match_facts.append({
                'match_id': mi.get('matchId'),
                'series_id': series_id,
                'venue_id': venue_id,
                'team1_id': team1.get('teamId'),
                'team2_id': team2.get('teamId'),

                'match_description': mi.get('matchDesc'),
                'match_format': mi.get('matchFormat'),
                'state': mi.get('state'),
                'status_result': mi.get('status'),
                'status_title': mi.get('stateTitle'),
                'start_date_ms': int(mi['startDate']) if mi.get('startDate') else None,
                'end_date_ms': int(mi['endDate']) if mi.get('endDate') else None,

                't1i1_runs': i1_t1['runs'], 't1i1_wickets': i1_t1['wickets'], 't1i1_overs': i1_t1['overs'], 't1i1_declared': i1_t1['isDeclared'],
                't2i1_runs': i1_t2['runs'], 't2i1_wickets': i1_t2['wickets'], 't2i1_overs': i1_t2['overs'], 't2i1_declared': i1_t2['isDeclared'],
                't1i2_runs': i2_t1['runs'], 't1i2_wickets': i2_t1['wickets'], 't1i2_overs': i2_t1['overs'], 't1i2_followon': i2_t1['isFollowOn'],
                't2i2_runs': i2_t2['runs'], 't2i2_wickets': i2_t2['wickets'], 't2i2_overs': i2_t2['overs'],
            })
            
    return unique_series, unique_venues, unique_teams, match_facts


def load_normalized_data_to_db(series_data, venues_data, teams_data, match_facts):
    """
    Creates tables and loads all extracted data using an active DB connection.
    Uses ON CONFLICT DO NOTHING for dimension tables to handle existing data.
    """
    conn = None
    try:
        conn = connect_to_postgres()
        cur = conn.cursor()

        # 1. Create tables in dependency order
        print("\n--- Creating Normalized Tables ---")
        cur.execute(CREATE_TEAMS_TABLE_SQL)
        cur.execute(CREATE_VENUES_TABLE_SQL)
        cur.execute(CREATE_SERIES_TABLE_SQL)
        cur.execute(CREATE_MATCHES_TABLE_SQL)
        conn.commit()
        print("All tables created successfully (or already existed).")


        # 2. Load Dimension Tables (UPSERT: ON CONFLICT DO NOTHING)
        print("\n--- Loading Dimension Data ---")
        
        # Load Teams
        print(f"Inserting {len(teams_data)} unique teams...")
        insert_teams = "INSERT INTO teams (team_id, team_name, team_sname) VALUES %s ON CONFLICT (team_id) DO NOTHING;"
        extras.execute_values(cur, insert_teams, list(teams_data))
        
        # Load Venues
        print(f"Inserting {len(venues_data)} unique venues...")
        insert_venues = "INSERT INTO venues (venue_id, venue_ground, venue_city, venue_timezone, venue_latitude, venue_longitude) VALUES %s ON CONFLICT (venue_id) DO NOTHING;"
        extras.execute_values(cur, insert_venues, list(venues_data))

        # Load Series
        print(f"Inserting {len(series_data)} unique series...")
        insert_series = "INSERT INTO series (series_id, series_name, start_date_ms, end_date_ms) VALUES %s ON CONFLICT (series_id) DO UPDATE SET series_name = EXCLUDED.series_name;"
        extras.execute_values(cur, insert_series, list(series_data))
        
        conn.commit()


        # 3. Load Fact Table (Matches)
        print("\n--- Loading Match Facts ---")
        
        # Prepare columns and values for executemany (faster insertion)
        if match_facts:
            columns = list(match_facts[0].keys())
            data_to_insert = [tuple(match.values()) for match in match_facts]
            
            # Use ON CONFLICT DO UPDATE to refresh match results if run again
            insert_matches_query = sql.SQL("""
                INSERT INTO matches ({}) 
                VALUES ({}) 
                ON CONFLICT (match_id) DO UPDATE 
                SET status_result = EXCLUDED.status_result, 
                    status_title = EXCLUDED.status_title,
                    last_updated = CURRENT_TIMESTAMP;
            """).format(
                sql.SQL(', ').join(map(sql.Identifier, columns)),
                sql.SQL(', ').join(sql.Placeholder() * len(columns))
            )
            
            print(f"Inserting {len(data_to_insert)} international match records...")
            cur.executemany(insert_matches_query, data_to_insert)
            conn.commit()
            print("All data loaded successfully.")
        else:
            print("No match data to insert.")

    except Exception as e:
        print(f"\nFATAL ERROR during DB operation: {e}")
        if conn:
            conn.rollback()
    finally:
        if conn:
            # We explicitly check for conn here because connect_to_postgres raises 
            # an exception on failure, meaning conn might not be assigned in the outer try block.
            try:
                cur.close()
            except UnboundLocalError:
                # cur might not be defined if conn failed immediately after creation
                pass
            conn.close()
            print("Database connection closed.")


def main():
    """Main function to orchestrate data fetching, normalization, and loading."""
    print("--- Starting International Cricket Match Data Loader ---")
    
    # 1. Fetch data
    raw_data = fetch_api_data(API_URL, HEADERS)
    if not raw_data:
        return

    # 2. Filter and Normalize Data
    series_data, venues_data, teams_data, match_facts = extract_normalized_data(raw_data)
    
    # 3. Load data to PostgreSQL
    load_normalized_data_to_db(series_data, venues_data, teams_data, match_facts)


if __name__ == '__main__':
    # We rely on the user having correctly set up the utils/db_connection.py 
    # and the psycopg2 library.
    main()

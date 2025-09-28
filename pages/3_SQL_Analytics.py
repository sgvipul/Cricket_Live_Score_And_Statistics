# cricket_analytics_app.py
import streamlit as st
import pandas as pd
import os
import sys
import psycopg2.errors
from psycopg2 import sql, extras


current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.append(project_root)


try:
    from utils.db_connection import connect_to_postgres
except ImportError:
    st.error("Error: Could not import 'connect_to_postgres' from utils.db_connection.")
    st.stop()


# --- 2. SQL QUERIES DICTIONARY ---
# Consolidated queries from sql_queries.sql
SQL_QUERIES = {
    "Q1: Find all players who represent India.": 
    """SELECT DISTINCT p.full_name, p.playing_role, p.batting_style, p.bowling_style FROM players p WHERE p.intl_team = 'India' ORDER BY p.full_name;""",
    
    "Q2: Show all cricket matches that were played in the last few days (7 days).": 
    """SELECT m.match_description, t1.team_name AS team_1, t2.team_name AS team_2, v.venue_ground || ', ' || v.venue_city AS venue_details, to_timestamp(m.start_date_ms / 1000) AS match_date FROM matches m INNER JOIN teams t1 ON m.team1_id = t1.team_id INNER JOIN teams t2 ON m.team2_id = t2.team_id INNER JOIN venues v ON m.venue_id = v.venue_id WHERE m.state = 'Complete' AND to_timestamp(m.end_date_ms / 1000) >= (NOW() - INTERVAL '7 days') ORDER BY m.end_date_ms DESC;""",
    
    "Q3: List the top 10 highest run scorers in ODI cricket.":
    """WITH PlayerStats AS (SELECT bs.player_id, SUM(bs.runs) AS total_runs, SUM(CASE WHEN bs.out_description NOT IN ('not out', 'did not bat') THEN 1 ELSE 0 END) AS total_dismissals, COUNT(CASE WHEN bs.runs >= 100 THEN 1 END) AS centuries FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id WHERE m.match_format = 'ODI' GROUP BY bs.player_id) SELECT p.full_name AS player_name, ps.total_runs, CASE WHEN ps.total_dismissals = 0 THEN ps.total_runs ELSE ROUND((ps.total_runs * 1.0) / ps.total_dismissals, 2) END AS batting_average, ps.centuries FROM PlayerStats ps INNER JOIN players p ON ps.player_id = p.player_id ORDER BY ps.total_runs DESC LIMIT 10;""",
    
    "Q4: Display all venues with capacity > 30,000.": 
    """SELECT venue_ground AS venue_name, venue_city AS city, venue_country AS country, capacity FROM venues WHERE capacity > 30000 ORDER BY capacity DESC;""",
    
    "Q5: Calculate how many matches each team has won.": 
    """SELECT t.team_name, COUNT(m.match_id) AS total_wins FROM matches m INNER JOIN teams t ON m.winner_id = t.team_id WHERE m.state = 'Complete' GROUP BY t.team_name ORDER BY total_wins DESC;""",
    
    "Q6: Count how many players belong to each playing role.": 
    """SELECT playing_role AS player_role, COUNT(player_id) AS total_players FROM players WHERE playing_role IS NOT NULL GROUP BY playing_role ORDER BY total_players DESC;""",
    
    "Q7: Find the highest individual batting score in each cricket format.": 
    """SELECT m.match_format, MAX(bs.runs) AS highest_individual_score FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id GROUP BY m.match_format ORDER BY highest_individual_score DESC;""",
    
    "Q8: Show all cricket series that started in 2024.": 
    """SELECT s.series_name, s.series_id, (SELECT m.match_format FROM matches m WHERE m.series_id = s.series_id GROUP BY m.match_format ORDER BY COUNT(*) DESC LIMIT 1) AS primary_match_format, to_timestamp(s.start_date_ms / 1000) AS series_start_date, COUNT(m.match_id) AS total_matches_played FROM series s INNER JOIN matches m ON s.series_id = m.series_id WHERE to_timestamp(s.start_date_ms / 1000) >= '2024-01-01 00:00:00'::timestamp AND to_timestamp(s.start_date_ms / 1000) < '2025-01-01 00:00:00'::timestamp GROUP BY s.series_id, s.series_name, s.start_date_ms ORDER BY series_start_date ASC;""",
    
    "Q9: Find all-rounders with >1000 runs AND >50 wickets.": 
    """WITH CareerBatting AS (SELECT player_id, SUM(runs) AS total_runs FROM batting_scores GROUP BY player_id), CareerBowling AS (SELECT player_id, SUM(wickets) AS total_wickets FROM bowling_scores GROUP BY player_id) SELECT p.full_name AS player_name, cb.total_runs, cw.total_wickets, p.playing_role FROM players p INNER JOIN CareerBatting cb ON p.player_id = cb.player_id INNER JOIN CareerBowling cw ON p.player_id = cw.player_id WHERE p.playing_role LIKE '%All%' AND cb.total_runs > 1000 AND cw.total_wickets > 50 ORDER BY cb.total_runs DESC;""",
    
    "Q10: Get details of the last 20 completed matches.": 
    """SELECT m.match_description, t1.team_name AS team_1, t2.team_name AS team_2, tw.team_name AS winning_team, m.win_margin_value, m.win_margin_type, v.venue_ground AS venue_name FROM matches m INNER JOIN teams t1 ON m.team1_id = t1.team_id INNER JOIN teams t2 ON m.team2_id = t2.team_id LEFT JOIN teams tw ON m.winner_id = tw.team_id INNER JOIN venues v ON m.venue_id = v.venue_id WHERE m.state = 'Complete' ORDER BY m.end_date_ms DESC LIMIT 20;""",
    
    "Q11: Compare player performance across formats (Min 2 formats).": 
    """WITH PlayerInnings AS (SELECT bs.player_id, m.match_format, bs.runs, (CASE WHEN bs.out_description NOT IN ('not out', 'did not bat') THEN 1 ELSE 0 END) AS is_dismissal FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id), FormatRuns AS (SELECT player_id, SUM(runs) AS total_runs_career, SUM(is_dismissal) AS total_dismissals_career, SUM(CASE WHEN match_format = 'TEST' THEN runs ELSE 0 END) AS runs_test, SUM(CASE WHEN match_format = 'ODI' THEN runs ELSE 0 END) AS runs_odi, SUM(CASE WHEN match_format = 'T20' THEN runs ELSE 0 END) AS runs_t20, COUNT(DISTINCT match_format) AS format_count FROM PlayerInnings GROUP BY player_id HAVING COUNT(DISTINCT match_format) >= 2) SELECT p.full_name AS player_name, fr.runs_test, fr.runs_odi, fr.runs_t20, CASE WHEN fr.total_dismissals_career = 0 THEN fr.total_runs_career ELSE ROUND((fr.total_runs_career * 1.0) / fr.total_dismissals_career, 2) END AS overall_batting_average FROM FormatRuns fr INNER JOIN players p ON fr.player_id = p.player_id ORDER BY overall_batting_average DESC;""",
    
    "Q12: Analyze team performance Home vs. Away.": 
    """WITH MatchResult AS (SELECT m.match_id, m.team1_id, m.team2_id, v.venue_country, CASE WHEN m.winner_id = m.team1_id THEN m.team1_id WHEN m.winner_id = m.team2_id THEN m.team2_id ELSE NULL END AS winner_id FROM matches m INNER JOIN venues v ON m.venue_id = v.venue_id WHERE m.state = 'Complete' AND m.winner_id IS NOT NULL) SELECT t.team_name, SUM(CASE WHEN r.winner_id = t.team_id AND t.team_country = r.venue_country THEN 1 ELSE 0 END) AS home_wins, SUM(CASE WHEN r.winner_id = t.team_id AND t.team_country != r.venue_country THEN 1 ELSE 0 END) AS away_wins FROM MatchResult r INNER JOIN teams t ON r.winner_id = t.team_id WHERE t.team_country IS NOT NULL GROUP BY t.team_name ORDER BY home_wins DESC, away_wins DESC;""",
    
    "Q13: Identify 100+ consecutive batting partnerships.": 
    """SELECT p1.full_name AS player_1, p2.full_name AS player_2, pt.partnership_runs, pt.innings_id, m.match_description FROM partnerships pt INNER JOIN players p1 ON pt.player1_id = p1.player_id INNER JOIN players p2 ON pt.player2_id = p2.player_id INNER JOIN matches m ON pt.match_id = m.match_id WHERE pt.partnership_runs >= 100 AND pt.is_consecutive_batsman = TRUE ORDER BY pt.partnership_runs DESC;""",
    
    "Q14: Examine bowling performance at different venues.": 
    """WITH FilteredBowlerStats AS (SELECT bs.player_id, m.venue_id, bs.economy, bs.wickets, (CAST(SPLIT_PART(bs.overs, '.', 1) AS INT) * 6 + CAST(SPLIT_PART(bs.overs, '.', 2) AS INT)) AS balls_bowled, m.match_id FROM bowling_scores bs INNER JOIN matches m ON bs.match_id = m.match_id) SELECT p.full_name AS bowler_name, v.venue_ground AS venue_name, COUNT(fbs.match_id) AS matches_played_at_venue, ROUND(AVG(CAST(REPLACE(fbs.economy, ',', '.') AS NUMERIC)), 2) AS average_economy_rate, SUM(fbs.wickets) AS total_wickets FROM FilteredBowlerStats fbs INNER JOIN players p ON fbs.player_id = p.player_id INNER JOIN venues v ON fbs.venue_id = v.venue_id GROUP BY p.full_name, v.venue_ground, fbs.player_id HAVING COUNT(fbs.match_id) >= 3 AND MIN(fbs.balls_bowled) >= 24 ORDER BY total_wickets DESC, average_economy_rate ASC;""",
    
    "Q15: Identify players excelling in close matches.": 
    """WITH FilteredMatches AS (SELECT match_id, winner_id FROM matches WHERE win_margin_type = 'runs' AND win_margin_value < 50 OR win_margin_type = 'wickets' AND win_margin_value < 5), PlayerMatchStats AS (SELECT fm.match_id, bs.player_id, bs.runs, m.team1_id, m.team2_id, fm.winner_id FROM FilteredMatches fm INNER JOIN batting_scores bs ON fm.match_id = bs.match_id INNER JOIN matches m ON fm.match_id = m.match_id) SELECT p.full_name AS player_name, COUNT(pms.match_id) AS total_close_matches_played, ROUND(AVG(pms.runs), 2) AS average_runs_in_close_matches, SUM(CASE WHEN pms.winner_id IN (pms.team1_id, pms.team2_id) THEN 1 ELSE 0 END) AS close_matches_won FROM PlayerMatchStats pms INNER JOIN players p ON pms.player_id = p.player_id GROUP BY p.full_name ORDER BY average_runs_in_close_matches DESC, total_close_matches_played DESC;""",
    
    "Q16: Track player batting performance changes over years (since 2020).": 
    """WITH PlayerInnings AS (SELECT bs.player_id, m.match_id, EXTRACT(YEAR FROM to_timestamp(m.start_date_ms / 1000)) AS match_year, bs.runs, bs.balls, CAST(REPLACE(bs.strike_rate, ',', '.') AS NUMERIC) AS strike_rate_numeric FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id WHERE to_timestamp(m.start_date_ms / 1000) >= '2020-01-01 00:00:00'::timestamp), YearlyStats AS (SELECT player_id, match_year, COUNT(DISTINCT match_id) AS matches_played, SUM(runs) AS total_runs, SUM(balls) AS total_balls, ROUND(SUM(runs) * 100.0 / NULLIF(SUM(balls), 0), 2) AS average_strike_rate FROM PlayerInnings GROUP BY player_id, match_year HAVING COUNT(DISTINCT match_id) >= 5) SELECT p.full_name AS player_name, ys.match_year, ys.matches_played, ROUND((ys.total_runs * 1.0) / ys.matches_played, 2) AS average_runs_per_match, ys.average_strike_rate FROM YearlyStats ys INNER JOIN players p ON ys.player_id = p.player_id ORDER BY p.full_name, ys.match_year DESC;""",
    
    "Q17: Investigate advantage of winning the toss.": 
    """SELECT m.toss_decision, COUNT(m.match_id) AS total_matches, SUM(CASE WHEN m.toss_winner_id = m.winner_id THEN 1 ELSE 0 END) AS wins_by_toss_winner, ROUND((SUM(CASE WHEN m.toss_winner_id = m.winner_id THEN 1 ELSE 0 END) * 100.0) / COUNT(m.match_id), 2) AS win_percentage_by_toss_winner FROM matches m WHERE m.state = 'Complete' AND m.winner_id IS NOT NULL AND m.toss_winner_id IS NOT NULL GROUP BY m.toss_decision ORDER BY win_percentage_by_toss_winner DESC;""",
    
    "Q18: Find the most economical limited-overs bowlers.": 
    """WITH BowlerInnings AS (SELECT bs.player_id, m.match_id, bs.runs AS runs_conceded, bs.wickets, (CAST(SPLIT_PART(bs.overs, '.', 1) AS INT) * 6 + CAST(SPLIT_PART(bs.overs, '.', 2) AS INT)) AS balls_bowled FROM bowling_scores bs INNER JOIN matches m ON bs.match_id = m.match_id WHERE m.match_format IN ('ODI', 'T20')), CareerStats AS (SELECT player_id, COUNT(DISTINCT match_id) AS matches_played, SUM(runs_conceded) AS total_runs_conceded, SUM(balls_bowled) AS total_balls_bowled, SUM(wickets) AS total_wickets FROM BowlerInnings GROUP BY player_id HAVING COUNT(DISTINCT match_id) >= 10 AND (SUM(balls_bowled) * 1.0) / COUNT(DISTINCT match_id) >= 12) SELECT p.full_name AS bowler_name, cs.matches_played, cs.total_wickets, ROUND((cs.total_runs_conceded * 6.0) / NULLIF(cs.total_balls_bowled, 0), 2) AS overall_economy_rate FROM CareerStats cs INNER JOIN players p ON cs.player_id = p.player_id ORDER BY overall_economy_rate ASC, cs.total_wickets DESC;""",
    
    "Q19: Determine most consistent batsmen (since 2022).": 
    """WITH QualifiedInnings AS (SELECT bs.player_id, bs.runs FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id WHERE bs.balls >= 10 AND to_timestamp(m.start_date_ms / 1000) >= '2022-01-01 00:00:00'::timestamp) SELECT p.full_name AS player_name, COUNT(qi.player_id) AS total_qualified_innings, ROUND(AVG(qi.runs), 2) AS average_runs, ROUND(STDDEV(qi.runs), 2) AS runs_standard_deviation FROM QualifiedInnings qi INNER JOIN players p ON qi.player_id = p.player_id GROUP BY p.full_name HAVING COUNT(qi.player_id) >= 10 ORDER BY runs_standard_deviation ASC, average_runs DESC;""",
    
    "Q20: Analyze matches played and average per format (Min 20 total matches).": 
    """WITH PlayerFormatStats AS (SELECT bs.player_id, m.match_format, SUM(bs.runs) AS total_runs, SUM(CASE WHEN bs.out_description NOT IN ('not out', 'did not bat') THEN 1 ELSE 0 END) AS total_dismissals, COUNT(DISTINCT m.match_id) AS matches_played FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id GROUP BY bs.player_id, m.match_format), PivotStats AS (SELECT player_id, SUM(matches_played) AS career_matches, SUM(CASE WHEN match_format = 'TEST' THEN matches_played ELSE 0 END) AS test_matches, SUM(CASE WHEN match_format = 'ODI' THEN matches_played ELSE 0 END) AS odi_matches, SUM(CASE WHEN match_format = 'T20' THEN matches_played ELSE 0 END) AS t20_matches, ROUND(SUM(CASE WHEN match_format = 'TEST' THEN total_runs ELSE 0 END) * 1.0 / NULLIF(SUM(CASE WHEN match_format = 'TEST' THEN total_dismissals ELSE 0 END), 0), 2) AS test_average, ROUND(SUM(CASE WHEN match_format = 'ODI' THEN total_runs ELSE 0 END) * 1.0 / NULLIF(SUM(CASE WHEN match_format = 'ODI' THEN total_dismissals ELSE 0 END), 0), 2) AS odi_average, ROUND(SUM(CASE WHEN match_format = 'T20' THEN total_runs ELSE 0 END) * 1.0 / NULLIF(SUM(CASE WHEN match_format = 'T20' THEN total_dismissals ELSE 0 END), 0), 2) AS t20_average FROM PlayerFormatStats GROUP BY player_id HAVING SUM(matches_played) >= 20) SELECT p.full_name AS player_name, ps.test_matches, ps.odi_matches, ps.t20_matches, COALESCE(ps.test_average, 0.00) AS test_average, COALESCE(ps.odi_average, 0.00) AS odi_average, COALESCE(ps.t20_average, 0.00) AS t20_average FROM PivotStats ps INNER JOIN players p ON ps.player_id = p.player_id ORDER BY ps.career_matches DESC;""",
    
    "Q21: Create a comprehensive player ranking score.": 
    """WITH PlayerCareerStats AS (SELECT p.player_id, p.full_name, SUM(bs.runs) AS total_runs, SUM(bs.balls) AS total_balls_faced, SUM(CASE WHEN bs.out_description NOT IN ('not out', 'did not bat') THEN 1 ELSE 0 END) AS total_dismissals, SUM(bw.wickets) AS total_wickets, SUM(bw.runs) AS total_runs_conceded, SUM(bw.balls_bowled) AS total_balls_bowled FROM players p LEFT JOIN batting_scores bs ON p.player_id = bs.player_id LEFT JOIN bowling_scores bw ON p.player_id = bw.player_id GROUP BY p.player_id, p.full_name), CalculatedStats AS (SELECT pcs.player_id, pcs.full_name, pcs.total_runs, pcs.total_wickets, CASE WHEN pcs.total_dismissals = 0 THEN pcs.total_runs ELSE ROUND((pcs.total_runs * 1.0) / NULLIF(pcs.total_dismissals, 0), 2) END AS batting_avg, CASE WHEN pcs.total_balls_faced = 0 THEN 0.00 ELSE ROUND((pcs.total_runs * 100.0) / NULLIF(pcs.total_balls_faced, 0), 2) END AS strike_rate, CASE WHEN pcs.total_wickets = 0 THEN 999.99 ELSE ROUND((pcs.total_runs_conceded * 1.0) / NULLIF(pcs.total_wickets, 0), 2) END AS bowling_avg, CASE WHEN pcs.total_balls_bowled = 0 THEN 99.99 ELSE ROUND((pcs.total_runs_conceded * 6.0) / NULLIF(pcs.total_balls_bowled, 0), 2) END AS economy_rate FROM PlayerCareerStats pcs), RankingScore AS (SELECT cs.player_id, cs.full_name, (cs.total_runs * 0.01) + (cs.batting_avg * 0.5) + (cs.strike_rate * 0.3) AS batting_points, (cs.total_wickets * 2.0) + ((50.0 - LEAST(cs.bowling_avg, 50.0)) * 0.5) + ((6.0 - LEAST(cs.economy_rate, 6.0)) * 2.0) AS bowling_points FROM CalculatedStats cs) SELECT rs.full_name, ROUND(rs.batting_points + rs.bowling_points, 2) AS total_ranking_score, ROUND(rs.batting_points, 2) AS batting_points, ROUND(rs.bowling_points, 2) AS bowling_points FROM RankingScore rs WHERE rs.batting_points + rs.bowling_points > 10 ORDER BY total_ranking_score DESC;""",
    
    "Q22: Build a head-to-head match prediction analysis (Last 3 years, Min 5 matches).": 
    """WITH RecentMatches AS (SELECT m.match_id, LEAST(m.team1_id, m.team2_id) AS team_a_id, GREATEST(m.team1_id, m.team2_id) AS team_b_id, m.winner_id, m.win_margin_value, m.win_margin_type FROM matches m WHERE m.state = 'Complete' AND to_timestamp(m.start_date_ms / 1000) >= (NOW() - INTERVAL '3 years')), HeadToHeadCounts AS (SELECT team_a_id, team_b_id, COUNT(match_id) AS total_matches_played, SUM(CASE WHEN winner_id = team_a_id THEN 1 ELSE 0 END) AS wins_team_a, SUM(CASE WHEN winner_id = team_b_id THEN 1 ELSE 0 END) AS wins_team_b FROM RecentMatches GROUP BY team_a_id, team_b_id HAVING COUNT(match_id) >= 5) SELECT ta.team_name AS team_a_name, tb.team_name AS team_b_name, hth.total_matches_played, hth.wins_team_a, hth.wins_team_b, ROUND((hth.wins_team_a * 100.0) / hth.total_matches_played, 2) AS team_a_win_percentage, ROUND((hth.wins_team_b * 100.0) / hth.total_matches_played, 2) AS team_b_win_percentage FROM HeadToHeadCounts hth INNER JOIN teams ta ON hth.team_a_id = ta.team_id INNER JOIN teams tb ON hth.team_b_id = tb.team_id ORDER BY total_matches_played DESC;""",
    
    "Q23: Analyze recent player form and momentum (Last 10 Batting Performances).": 
    """WITH PlayerInningsOrdered AS (SELECT bs.player_id, bs.runs, bs.balls, CAST(REPLACE(bs.strike_rate, ',', '.') AS NUMERIC) AS strike_rate_numeric, ROW_NUMBER() OVER (PARTITION BY bs.player_id ORDER BY m.start_date_ms DESC) AS innings_seq_desc FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id WHERE bs.balls > 0), RecentAverages AS (SELECT pio.player_id, pio.innings_seq_desc, AVG(pio.runs) OVER (PARTITION BY pio.player_id ORDER BY pio.innings_seq_desc ASC ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) AS avg_runs_last_5, SUM(CASE WHEN pio.runs >= 50 THEN 1 ELSE 0 END) OVER (PARTITION BY pio.player_id ORDER BY pio.innings_seq_desc ASC ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) AS fifties_last_10, AVG(pio.runs) OVER (PARTITION BY pio.player_id ORDER BY pio.innings_seq_desc ASC ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) AS avg_runs_last_10 FROM PlayerInningsOrdered pio WHERE pio.innings_seq_desc <= 10) SELECT p.full_name AS player_name, MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_5 END) AS avg_runs_last_5_matches, MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_10 END) AS avg_runs_last_10_matches, MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.fifties_last_10 END) AS fifties_in_last_10, CASE WHEN MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_5 END) > 50 AND MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.fifties_last_10 END) >= 3 THEN 'Excellent Form' WHEN MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_5 END) > MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_10 END) THEN 'Good Form (Improving)' WHEN MAX(CASE WHEN ra.innings_seq_desc = 1 THEN ra.avg_runs_last_10 END) >= 25 THEN 'Average Form' ELSE 'Poor Form' END AS current_form_category FROM RecentAverages ra INNER JOIN players p ON ra.player_id = p.player_id GROUP BY p.full_name HAVING COUNT(ra.innings_seq_desc) >= 5 ORDER BY avg_runs_last_5_matches DESC;""",
    
    "Q24: Study successful batting partnerships (Min 5 partnerships).": 
    """WITH PartnershipStats AS (SELECT pt.player1_id, pt.player2_id, COUNT(*) AS total_partnerships, ROUND(AVG(pt.partnership_runs), 2) AS average_partnership_runs, MAX(pt.partnership_runs) AS highest_partnership_score, SUM(CASE WHEN pt.partnership_runs >= 50 THEN 1 ELSE 0 END) AS partnerships_over_50 FROM partnerships pt WHERE pt.is_consecutive_batsman = TRUE GROUP BY pt.player1_id, pt.player2_id HAVING COUNT(*) >= 5) SELECT p1.full_name AS player_1_name, p2.full_name AS player_2_name, ps.total_partnerships, ps.average_partnership_runs, ps.highest_partnership_score, ROUND((ps.partnerships_over_50 * 100.0) / ps.total_partnerships, 2) AS success_rate_pct FROM PartnershipStats ps INNER JOIN players p1 ON ps.player1_id = p1.player_id INNER JOIN players p2 ON ps.player2_id = p2.player_id ORDER BY success_rate_pct DESC, average_partnership_runs DESC;""",
    
    "Q25: Perform a time-series analysis of player performance evolution (Quarterly Averages).": 
    """WITH PlayerQuarterlyStats AS (SELECT bs.player_id, EXTRACT(YEAR FROM to_timestamp(m.start_date_ms / 1000)) AS match_year, EXTRACT(QUARTER FROM to_timestamp(m.start_date_ms / 1000)) AS match_quarter, SUM(bs.runs) AS total_runs_qtr, SUM(CASE WHEN bs.out_description NOT IN ('not out', 'did not bat') THEN 1 ELSE 0 END) AS total_dismissals_qtr FROM batting_scores bs INNER JOIN matches m ON bs.match_id = m.match_id GROUP BY bs.player_id, match_year, match_quarter HAVING COUNT(m.match_id) >= 2), QuarterlyMetrics AS (SELECT pqs.player_id, pqs.match_year, pqs.match_quarter, ROUND(pqs.total_runs_qtr * 1.0 / NULLIF(pqs.total_dismissals_qtr, 0), 2) AS avg_runs_qtr, LAG(ROUND(pqs.total_runs_qtr * 1.0 / NULLIF(pqs.total_dismissals_qtr, 0), 2)) OVER (PARTITION BY pqs.player_id ORDER BY pqs.match_year, pqs.match_quarter) AS prev_avg_runs_qtr FROM PlayerQuarterlyStats pqs) SELECT p.full_name AS player_name, qm.match_year, qm.match_quarter, qm.avg_runs_qtr, qm.prev_avg_runs_qtr, CASE WHEN qm.prev_avg_runs_qtr IS NULL THEN 'Career Start' WHEN qm.avg_runs_qtr > qm.prev_avg_runs_qtr * 1.20 THEN 'Career Ascending' WHEN qm.avg_runs_qtr < qm.prev_avg_runs_qtr * 0.80 THEN 'Career Declining' ELSE 'Career Stable' END AS career_trajectory FROM QuarterlyMetrics qm INNER JOIN players p ON qm.player_id = p.player_id WHERE qm.avg_runs_qtr IS NOT NULL ORDER BY p.full_name, qm.match_year, qm.match_quarter;"""
}

# --- 3. STREAMLIT APPLICATION LOGIC ---

def execute_query(query):
    """Connects to Postgres and executes the given query, returning results."""
    conn = None
    df = pd.DataFrame()
    try:
        conn = connect_to_postgres()
        if conn:
            df = pd.read_sql(query, conn)
        else:
            st.warning("Database connection failed. Please check connection details in `utils/db_connection.py`.")
            return None
    except psycopg2.Error as e:
        st.error(f"PostgreSQL Execution Error: {e}")
        return None
    except Exception as e:
        st.error(f"An unexpected error occurred: {e}")
        return None
    finally:
        if conn:
            conn.close()
    return df

def main_app():
    """Renders the Streamlit application page."""
    st.set_page_config(layout="wide", page_title="Cricket Data Analytics Dashboard")
    st.title("🏏 Cricket Data Analytics Dashboard")
    st.markdown("Select an analytical question and execute the corresponding SQL query against your PostgreSQL database.")
    
    # --- UI Elements ---
    
    # Dropdown
    question_options = list(SQL_QUERIES.keys())
    selected_question = st.selectbox(
        "**Select an Analytical Question:**",
        question_options
    )
    
    current_query = SQL_QUERIES[selected_question]

    st.markdown("---")

    # Buttons and Query Display
    col1, col2 = st.columns([1, 1])

    with col1:
        # State to store the query for viewing
        if st.button("View Query", key="view_query"):
            st.session_state['show_query'] = True
    
    with col2:
        # State to trigger query execution
        if st.button("Execute Query", key="execute_query"):
            st.session_state['execute'] = True
    
    # --- Query Display Logic ---
    if st.session_state.get('show_query', False):
        st.subheader("📝 SQL Query for Selected Question")
        st.code(current_query, language='sql')
        st.session_state['show_query'] = False
        st.session_state['execute'] = False # Reset execute flag if viewing query

    # --- Execution Logic ---
    if st.session_state.get('execute', False):
        st.subheader(f"📊 Results for: {selected_question}")
        
        # Display a spinner while querying
        with st.spinner(f"Executing Query..."):
            results_df = execute_query(current_query)

        if results_df is not None:
            if not results_df.empty:
                st.success(f"Query executed successfully! Found {len(results_df)} records.")
                st.dataframe(results_df, use_container_width=True)
            else:
                st.info("Query executed successfully, but returned no results. Check your data filters or table population.")
        
        st.session_state['execute'] = False # Reset the execution flag


# --- Run the App ---
if __name__ == "__main__":
    # Initialize Streamlit session state keys if not present
    if 'execute' not in st.session_state:
        st.session_state['execute'] = False
    if 'show_query' not in st.session_state:
        st.session_state['show_query'] = False

    main_app()
import psycopg2
from psycopg2 import OperationalError

# Define your connection parameters
# REPLACE THESE WITH YOUR ACTUAL LOCAL CREDENTIALS
DB_HOST = "localhost"
DB_NAME = "crickbuzz"
DB_USER = "postgres"
DB_PASSWORD = "Vipul1997"
DB_PORT = "5432"

def connect_to_postgres():
    """
    Establishes and returns an active connection object to the PostgreSQL database.
    (Does NOT close the connection; the caller is responsible for closing it.)
    """
    try:
        # Establish the connection
        conn = psycopg2.connect(
            host=DB_HOST,
            database=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            port=DB_PORT
        )
        return conn
    except OperationalError as e:
        # Handle connection errors
        print(f"❌ The error '{e}' occurred during connection attempt.")
        # Raise the exception to notify the caller (load_normalized_data.py)
        raise

if __name__ == "__main__":
    # Example usage for testing purposes
    conn = None
    try:
        conn = connect_to_postgres()
        print("✅ Connection to PostgreSQL successful!")

        cursor = conn.cursor()
        cursor.execute("SELECT version();")
        db_version = cursor.fetchone()
        print(f"PostgreSQL database version: {db_version[0]}")
        cursor.close()
        
    except OperationalError:
        pass # Error already printed in connect_to_postgres
    finally:
        if conn:
            conn.close()
            print("Connection closed.")

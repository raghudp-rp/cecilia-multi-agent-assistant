import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

# Load database settings from the project root .env file.
PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

try:
    # Connect using the dedicated application account.
    with psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    ) as connection:

        # Read connection details without exposing credentials.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_database(), current_user, version();"
            )
            database, user, version = cursor.fetchone()

        print("PostgreSQL connection successful!")
        print(f"Database: {database}")
        print(f"User: {user}")
        print(f"Server: {version.split(',')[0]}")

except Exception as error:
    print(f"PostgreSQL connection failed: {error}")

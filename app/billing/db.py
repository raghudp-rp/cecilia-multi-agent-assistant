
"""
Shared PostgreSQL connection management for Cecilia.

All agents use this module to access the observability
and billing database.
"""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv


# Locate the project root and load its environment settings.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def get_connection():
    """
    Open and return a PostgreSQL database connection.

    The caller is responsible for closing the connection.
    Use the connection as a context manager wherever possible.
    """

    # Read database configuration from environment variables.
    required_settings = [
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
    ]

    missing_settings = [
        setting
        for setting in required_settings
        if not os.getenv(setting)
    ]

    if missing_settings:
        raise ValueError(
            "Missing database configuration: "
            + ", ".join(missing_settings)
        )

    # Establish a connection using the application account.
    return psycopg.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT")),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        connect_timeout=10,
        application_name="Cecilia",
    )

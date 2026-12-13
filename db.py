"""MySQL connection helpers for the e-commerce application."""

import os
from contextlib import contextmanager
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().with_name(".env"))


class DatabaseConfigurationError(RuntimeError):
    """Raised when required MySQL settings are missing or invalid."""


class DatabaseConnectionError(RuntimeError):
    """Raised when a MySQL connection cannot be established."""


def get_db_connection():
    """Open and return a connection to the configured MySQL database."""
    host = os.getenv("MYSQL_HOST")
    user = os.getenv("MYSQL_USER")
    password = os.getenv("MYSQL_PASSWORD")
    database = os.getenv("MYSQL_DATABASE")
    raw_port = os.getenv("MYSQL_PORT", "3306")

    missing = [
        name
        for name, value in (
            ("MYSQL_HOST", host),
            ("MYSQL_USER", user),
            ("MYSQL_PASSWORD", password),
            ("MYSQL_DATABASE", database),
        )
        if value is None
    ]
    if missing:
        raise DatabaseConfigurationError(
            "Missing required MySQL settings: " + ", ".join(missing)
        )

    try:
        port = int(raw_port)
    except ValueError as exc:
        raise DatabaseConfigurationError("MYSQL_PORT must be an integer.") from exc

    try:
        return mysql.connector.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            connection_timeout=5,
        )
    except mysql.connector.Error as exc:
        raise DatabaseConnectionError(
            f"Could not connect to MySQL database '{database}' at {host}:{port}."
        ) from exc


@contextmanager
def database_cursor(*, dictionary=True):
    """Yield a cursor and connection, closing both even if a query fails."""
    connection = get_db_connection()
    try:
        cursor = connection.cursor(dictionary=dictionary)
        try:
            yield connection, cursor
        finally:
            cursor.close()
    finally:
        connection.close()

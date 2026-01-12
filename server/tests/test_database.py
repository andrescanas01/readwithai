"""Tests for database initialization and connection management."""

import sqlite3
from pathlib import Path

import pytest


def test_database_initialization(test_db):
    """Test that database tables are created correctly."""
    from app import database

    conn = database.get_connection()
    cursor = conn.cursor()

    # Check all tables exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = {row[0] for row in cursor.fetchall()}

    expected_tables = {"users", "user_profiles", "known_words", "user_stories", "auth_tokens"}
    assert expected_tables.issubset(tables), f"Missing tables: {expected_tables - tables}"

    conn.close()


def test_users_table_schema(test_db):
    """Test users table has correct columns."""
    from app import database

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(users)")
    columns = {row[1] for row in cursor.fetchall()}

    assert "id" in columns
    assert "username" in columns
    assert "password_hash" in columns
    assert "created_at" in columns

    conn.close()


def test_user_profiles_table_schema(test_db):
    """Test user_profiles table has correct columns."""
    from app import database

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(user_profiles)")
    columns = {row[1] for row in cursor.fetchall()}

    assert "id" in columns
    assert "user_id" in columns
    assert "birthday" in columns
    assert "gender" in columns
    assert "onboarding_completed" in columns

    conn.close()


def test_known_words_table_schema(test_db):
    """Test known_words table has correct columns."""
    from app import database

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(known_words)")
    columns = {row[1] for row in cursor.fetchall()}

    assert "id" in columns
    assert "user_id" in columns
    assert "word" in columns
    assert "added_at" in columns
    assert "source" in columns

    conn.close()


def test_user_stories_table_schema(test_db):
    """Test user_stories table has correct columns."""
    from app import database

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(user_stories)")
    columns = {row[1] for row in cursor.fetchall()}

    assert "id" in columns
    assert "user_id" in columns
    assert "title" in columns
    assert "content" in columns
    assert "new_words" in columns
    assert "completed" in columns

    conn.close()


def test_foreign_keys_enabled(test_db):
    """Test that foreign key constraints are enforced."""
    from app import database

    with database.get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys")
        result = cursor.fetchone()
        assert result[0] == 1, "Foreign keys should be enabled"


def test_database_context_manager_commits(test_db):
    """Test that context manager commits on success."""
    from app import database

    # Insert a user
    with database.get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            ("contextuser", "hash123"),
        )

    # Verify user exists in a new connection
    with database.get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE username = ?", ("contextuser",))
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "contextuser"


def test_database_context_manager_rollbacks(test_db):
    """Test that context manager rolls back on error."""
    from app import database

    try:
        with database.get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                ("rollbackuser", "hash123"),
            )
            # Force an error
            raise ValueError("Intentional error")
    except ValueError:
        pass

    # Verify user was not inserted
    with database.get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE username = ?", ("rollbackuser",))
        row = cursor.fetchone()
        assert row is None


def test_database_path_created(test_db):
    """Test that database file is created at expected path."""
    assert test_db.exists(), "Database file should exist"

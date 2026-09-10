"""Pytest configuration and fixtures for ReadWithAI tests."""

import os
import tempfile
from pathlib import Path

import pytest

# Set test database path before importing app modules
_test_db_dir = tempfile.mkdtemp()
os.environ["READWITHAI_TEST_DB_DIR"] = _test_db_dir


@pytest.fixture(scope="function")
def test_db():
    """Create a fresh test database for each test."""
    from app import database

    # Use a unique temp file for each test
    test_db_path = Path(_test_db_dir) / f"test_{os.getpid()}_{id(object())}.db"

    # Patch the database path
    original_path = database.DATABASE_PATH
    database.DATABASE_PATH = test_db_path

    # Initialize fresh database
    database.init_database()

    yield test_db_path

    # Cleanup
    database.DATABASE_PATH = original_path
    if test_db_path.exists():
        test_db_path.unlink()


@pytest.fixture
def sample_user(test_db):
    """Create a sample user for testing."""
    from app import models

    user = models.create_user("testuser", "hashedpassword123")
    return user


@pytest.fixture
def sample_user_with_words(sample_user):
    """Create a sample user with known words."""
    from app import models

    words = ["the", "cat", "sat", "on", "mat", "dog", "run", "see"]
    models.add_known_words(sample_user.id, words, "onboarding")
    return sample_user

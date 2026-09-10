"""Authentication utilities for ReadWithAI."""

from __future__ import annotations

import secrets
from typing import Optional

import bcrypt

from . import models


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def generate_token() -> str:
    """Generate a secure random token."""
    return secrets.token_urlsafe(32)


def register_user(username: str, password: str) -> tuple[Optional[models.User], Optional[str]]:
    """Register a new user and return (user, token) or (None, None) if failed."""
    # Validate input
    if not username or len(username) < 3:
        return None, None
    if not password or len(password) < 6:
        return None, None

    # Hash password and create user
    password_hash = hash_password(password)
    user = models.create_user(username.strip(), password_hash)

    if not user:
        return None, None

    # Generate auth token
    token = generate_token()
    models.create_auth_token(user.id, token)

    return user, token


def login_user(username: str, password: str) -> tuple[Optional[models.User], Optional[str]]:
    """Authenticate a user and return (user, token) or (None, None) if failed."""
    user = models.get_user_by_username(username)
    if not user:
        return None, None

    if not verify_password(password, user.password_hash):
        return None, None

    # Generate new auth token
    token = generate_token()
    models.create_auth_token(user.id, token)

    return user, token


def logout_user(token: str) -> bool:
    """Logout by deleting the auth token. Returns True if successful."""
    return models.delete_auth_token(token)


def get_current_user(token: str) -> Optional[models.User]:
    """Get the current user from an auth token."""
    if not token:
        return None
    return models.get_user_by_token(token)


def get_user_info(user: models.User) -> dict:
    """Get user info including onboarding status."""
    profile = models.get_user_profile(user.id)
    return {
        "user_id": user.id,
        "username": user.username,
        "onboarding_completed": profile.onboarding_completed if profile else False,
    }

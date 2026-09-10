"""Tests for authentication module."""

import base64


class TestPasswordHashing:
    """Tests for password hashing functions."""

    def test_hash_password(self, test_db):
        """Test that password hashing produces different output."""
        from app import auth

        password = "testpassword123"
        hashed = auth.hash_password(password)

        assert hashed != password
        assert hashed.startswith(("$2a$", "$2b$", "$2y$"))
        assert len(hashed) == 60

    def test_hash_password_different_each_time(self, test_db):
        """Test that same password produces different hashes (due to salt)."""
        from app import auth

        password = "testpassword123"
        hash1 = auth.hash_password(password)
        hash2 = auth.hash_password(password)

        assert hash1 != hash2

    def test_verify_password_correct(self, test_db):
        """Test verifying correct password."""
        from app import auth

        password = "testpassword123"
        hashed = auth.hash_password(password)

        assert auth.verify_password(password, hashed) is True

    def test_verify_password_incorrect(self, test_db):
        """Test verifying incorrect password."""
        from app import auth

        password = "testpassword123"
        hashed = auth.hash_password(password)

        assert auth.verify_password("wrongpassword", hashed) is False


class TestTokenGeneration:
    """Tests for token generation."""

    def test_generate_token_unique(self, test_db):
        """Test that tokens are unique and preserve 256 bits of random payload."""
        from app import auth

        tokens = [auth.generate_token() for _ in range(100)]
        assert len(set(tokens)) == 100
        assert all(
            len(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))) == 32
            for token in tokens
        )


class TestUserRegistration:
    """Tests for user registration."""

    def test_register_user_success(self, test_db):
        """Test successful user registration."""
        from app import auth

        user, token = auth.register_user("newuser", "password123")

        assert user is not None
        assert user.username == "newuser"
        assert token is not None
        assert auth.get_current_user(token) == user

    def test_register_user_duplicate(self, test_db):
        """Test that duplicate usernames fail."""
        from app import auth

        auth.register_user("dupuser", "password123")
        user, token = auth.register_user("dupuser", "password456")

        assert user is None
        assert token is None

    def test_register_user_short_username(self, test_db):
        """Test that short usernames fail."""
        from app import auth

        user, token = auth.register_user("ab", "password123")

        assert user is None
        assert token is None

    def test_register_user_short_password(self, test_db):
        """Test that short passwords fail."""
        from app import auth

        user, token = auth.register_user("validuser", "short")

        assert user is None
        assert token is None

    def test_register_user_empty_username(self, test_db):
        """Test that empty usernames fail."""
        from app import auth

        user, token = auth.register_user("", "password123")

        assert user is None
        assert token is None


class TestUserLogin:
    """Tests for user login."""

    def test_login_user_success(self, test_db):
        """Test successful login."""
        from app import auth

        # First register
        auth.register_user("loginuser", "password123")

        # Then login
        user, token = auth.login_user("loginuser", "password123")

        assert user is not None
        assert user.username == "loginuser"
        assert token is not None
        assert auth.get_current_user(token) == user

    def test_login_user_wrong_password(self, test_db):
        """Test login with wrong password."""
        from app import auth

        auth.register_user("loginuser2", "password123")
        user, token = auth.login_user("loginuser2", "wrongpassword")

        assert user is None
        assert token is None

    def test_login_user_nonexistent(self, test_db):
        """Test login with nonexistent user."""
        from app import auth

        user, token = auth.login_user("nonexistent", "password123")

        assert user is None
        assert token is None

    def test_login_generates_new_token(self, test_db):
        """Test that each login generates a new token."""
        from app import auth

        auth.register_user("multilogin", "password123")

        _, token1 = auth.login_user("multilogin", "password123")
        _, token2 = auth.login_user("multilogin", "password123")

        assert token1 != token2


class TestCurrentUser:
    """Tests for getting current user from token."""

    def test_get_current_user_valid(self, test_db):
        """Test getting user with valid token."""
        from app import auth

        _, token = auth.register_user("tokenuser", "password123")
        user = auth.get_current_user(token)

        assert user is not None
        assert user.username == "tokenuser"

    def test_get_current_user_invalid(self, test_db):
        """Test getting user with invalid token."""
        from app import auth

        user = auth.get_current_user("invalid_token_xyz")
        assert user is None

    def test_get_current_user_empty(self, test_db):
        """Test getting user with empty token."""
        from app import auth

        user = auth.get_current_user("")
        assert user is None


class TestLogout:
    """Tests for logout functionality."""

    def test_logout_success(self, test_db):
        """Test successful logout."""
        from app import auth

        _, token = auth.register_user("logoutuser", "password123")

        # Token should work before logout
        assert auth.get_current_user(token) is not None

        # Logout
        success = auth.logout_user(token)
        assert success is True

        # Token should not work after logout
        assert auth.get_current_user(token) is None

    def test_logout_invalid_token(self, test_db):
        """Test logout with invalid token."""
        from app import auth

        success = auth.logout_user("invalid_token")
        assert success is False


class TestUserInfo:
    """Tests for user info retrieval."""

    def test_get_user_info(self, test_db):
        """Test getting user info."""
        from app import auth

        user, _ = auth.register_user("infouser", "password123")
        info = auth.get_user_info(user)

        assert info["user_id"] == user.id
        assert info["username"] == "infouser"
        assert info["onboarding_completed"] is False

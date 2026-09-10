"""Tests for database models and CRUD operations."""

from datetime import date



class TestUserOperations:
    """Tests for user CRUD operations."""

    def test_create_user(self, test_db):
        """Test creating a new user."""
        from app import models

        user = models.create_user("newuser", "hashedpw123")
        assert user is not None
        assert user.id > 0
        assert user.username == "newuser"
        assert user.password_hash == "hashedpw123"

    def test_create_duplicate_user(self, test_db):
        """Test that duplicate usernames are rejected."""
        from app import models

        user1 = models.create_user("dupuser", "hash1")
        assert user1 is not None

        user2 = models.create_user("dupuser", "hash2")
        assert user2 is None, "Duplicate username should return None"

    def test_get_user_by_id(self, sample_user):
        """Test retrieving user by ID."""
        from app import models

        user = models.get_user_by_id(sample_user.id)
        assert user is not None
        assert user.username == sample_user.username

    def test_get_user_by_id_not_found(self, test_db):
        """Test retrieving non-existent user returns None."""
        from app import models

        user = models.get_user_by_id(99999)
        assert user is None

    def test_get_user_by_username(self, sample_user):
        """Test retrieving user by username."""
        from app import models

        user = models.get_user_by_username("testuser")
        assert user is not None
        assert user.id == sample_user.id

    def test_get_user_by_username_not_found(self, test_db):
        """Test retrieving non-existent username returns None."""
        from app import models

        user = models.get_user_by_username("nonexistent")
        assert user is None

    def test_profile_created_with_user(self, sample_user):
        """Test that profile is automatically created with user."""
        from app import models

        profile = models.get_user_profile(sample_user.id)
        assert profile is not None
        assert profile.user_id == sample_user.id
        assert profile.onboarding_completed is False


class TestProfileOperations:
    """Tests for user profile operations."""

    def test_update_profile_birthday(self, sample_user):
        """Test updating profile birthday."""
        from app import models

        birthday = date(2018, 5, 15)
        success = models.update_user_profile(sample_user.id, birthday=birthday)
        assert success is True

        profile = models.get_user_profile(sample_user.id)
        assert profile.birthday == birthday

    def test_update_profile_gender(self, sample_user):
        """Test updating profile gender."""
        from app import models

        success = models.update_user_profile(sample_user.id, gender="boy")
        assert success is True

        profile = models.get_user_profile(sample_user.id)
        assert profile.gender == "boy"

    def test_update_profile_onboarding_completed(self, sample_user):
        """Test updating onboarding status."""
        from app import models

        success = models.update_user_profile(sample_user.id, onboarding_completed=True)
        assert success is True

        profile = models.get_user_profile(sample_user.id)
        assert profile.onboarding_completed is True

    def test_update_profile_multiple_fields(self, sample_user):
        """Test updating multiple profile fields at once."""
        from app import models

        success = models.update_user_profile(
            sample_user.id,
            birthday=date(2019, 3, 20),
            gender="girl",
            onboarding_completed=True,
        )
        assert success is True

        profile = models.get_user_profile(sample_user.id)
        assert profile.birthday == date(2019, 3, 20)
        assert profile.gender == "girl"
        assert profile.onboarding_completed is True


class TestKnownWordsOperations:
    """Tests for known words operations."""

    def test_add_known_words_lowercase(self, sample_user):
        """Test that words are stored lowercase."""
        from app import models

        words = ["CAT", "Dog", "RuN"]
        count = models.add_known_words(sample_user.id, words)

        assert count == 3
        stored_words = models.get_known_words(sample_user.id)
        assert stored_words == ["cat", "dog", "run"]

    def test_add_duplicate_words(self, sample_user):
        """Test that duplicate words are ignored."""
        from app import models

        # Add initial words
        count1 = models.add_known_words(sample_user.id, ["cat", "dog"])
        assert count1 == 2

        # Try to add some duplicates
        count2 = models.add_known_words(sample_user.id, ["cat", "bird"])
        assert count2 == 1  # Only bird should be added

    def test_get_known_words(self, sample_user_with_words):
        """Test retrieving known words."""
        from app import models

        words = models.get_known_words(sample_user_with_words.id)
        assert words == ["cat", "dog", "mat", "on", "run", "sat", "see", "the"]

    def test_get_known_words_empty(self, sample_user):
        """Test getting words when none exist."""
        from app import models

        words = models.get_known_words(sample_user.id)
        assert words == []

    def test_remove_known_word(self, sample_user_with_words):
        """Test removing a known word."""
        from app import models

        success = models.remove_known_word(sample_user_with_words.id, "cat")
        assert success is True

        words = models.get_known_words(sample_user_with_words.id)
        assert "cat" not in words

    def test_remove_nonexistent_word(self, sample_user):
        """Test removing word that doesn't exist."""
        from app import models

        success = models.remove_known_word(sample_user.id, "nonexistent")
        assert success is False

    def test_add_words_with_source(self, sample_user):
        """Test adding words with custom source."""
        from app import models

        words = ["new", "story", "words"]
        count = models.add_known_words(sample_user.id, words, source="story_completion")
        assert count == 3
        with models.get_db() as conn:
            rows = conn.execute(
                "SELECT word, source FROM known_words WHERE user_id = ? ORDER BY word",
                (sample_user.id,),
            ).fetchall()
        assert [(row["word"], row["source"]) for row in rows] == [
            ("new", "story_completion"),
            ("story", "story_completion"),
            ("words", "story_completion"),
        ]


class TestUserStoriesOperations:
    """Tests for user stories operations."""

    def test_create_user_story(self, sample_user):
        """Test creating a story."""
        from app import models

        story = models.create_user_story(
            user_id=sample_user.id,
            title="The Cat's Day",
            content="The cat sat on the mat. The cat was happy.",
            new_words=["happy"],
        )
        assert story is not None
        assert story.id > 0
        assert story.title == "The Cat's Day"
        assert story.new_words == ["happy"]
        assert story.completed is False

    def test_get_user_story(self, sample_user):
        """Test retrieving a story by ID."""
        from app import models

        created = models.create_user_story(
            user_id=sample_user.id,
            title="Test Story",
            content="Test content",
            new_words=[],
        )

        story = models.get_user_story(created.id)
        assert story is not None
        assert story.id == created.id
        assert story.user_id == sample_user.id
        assert story.title == "Test Story"
        assert story.content == "Test content"
        assert story.new_words == []
        assert story.completed is False

    def test_get_user_stories(self, sample_user):
        """Test retrieving all stories for a user."""
        from app import models

        # Create multiple stories
        models.create_user_story(sample_user.id, "Story 1", "Content 1", [])
        models.create_user_story(sample_user.id, "Story 2", "Content 2", ["word1"])
        models.create_user_story(sample_user.id, "Story 3", "Content 3", ["word2"])

        stories = models.get_user_stories(sample_user.id)
        assert {
            (story.title, story.content, tuple(story.new_words)) for story in stories
        } == {
            ("Story 1", "Content 1", ()),
            ("Story 2", "Content 2", ("word1",)),
            ("Story 3", "Content 3", ("word2",)),
        }

    def test_get_user_stories_empty(self, sample_user):
        """Test getting stories when none exist."""
        from app import models

        stories = models.get_user_stories(sample_user.id)
        assert stories == []

    def test_mark_story_completed(self, sample_user):
        """Test marking a story as completed."""
        from app import models

        story = models.create_user_story(
            user_id=sample_user.id,
            title="Story to Complete",
            content="Content here",
            new_words=[],
        )
        assert story.completed is False

        success = models.mark_story_completed(story.id)
        assert success is True

        updated = models.get_user_story(story.id)
        assert updated.completed is True


class TestAuthTokenOperations:
    """Tests for auth token operations."""

    def test_create_duplicate_token(self, sample_user):
        """Test that duplicate tokens are rejected."""
        from app import models

        models.create_auth_token(sample_user.id, "same_token")
        success = models.create_auth_token(sample_user.id, "same_token")
        assert success is False

    def test_get_user_by_token(self, sample_user):
        """Test retrieving user by token."""
        from app import models

        token = "valid_token_456"
        models.create_auth_token(sample_user.id, token)

        user = models.get_user_by_token(token)
        assert user is not None
        assert user.id == sample_user.id

    def test_get_user_by_invalid_token(self, test_db):
        """Test that invalid token returns None."""
        from app import models

        user = models.get_user_by_token("invalid_token")
        assert user is None

    def test_delete_auth_token(self, sample_user):
        """Test deleting an auth token (logout)."""
        from app import models

        token = "token_to_delete"
        models.create_auth_token(sample_user.id, token)

        success = models.delete_auth_token(token)
        assert success is True

        # Token should no longer work
        user = models.get_user_by_token(token)
        assert user is None

    def test_delete_user_tokens(self, sample_user):
        """Test deleting all tokens for a user."""
        from app import models

        # Create multiple tokens
        models.create_auth_token(sample_user.id, "token1")
        models.create_auth_token(sample_user.id, "token2")
        models.create_auth_token(sample_user.id, "token3")

        count = models.delete_user_tokens(sample_user.id)
        assert count == 3

        # All tokens should be invalid
        assert models.get_user_by_token("token1") is None
        assert models.get_user_by_token("token2") is None
        assert models.get_user_by_token("token3") is None

"""End-to-end browser automation tests for illustrations and animations.

These tests use Playwright to verify that:
1. Illustration and animation endpoints return exact browser-visible contracts
2. Safe validation failures remain deterministic from a browser context
3. Explicitly opted-in media generation returns the documented job contract

Note: These tests require a running server and may take longer to execute.
Run with: uv run pytest server/tests/e2e/ --browser chromium
"""

import json
import os

import pytest
import pytest_asyncio

# Skip if playwright not installed
pytest.importorskip("playwright")

from playwright.async_api import async_playwright


# Test configuration
TEST_SERVER_URL = os.getenv("TEST_SERVER_URL", "http://localhost:8000")
RUN_MEDIA_GENERATION_E2E = os.getenv("RUN_MEDIA_GENERATION_E2E") == "1"


@pytest_asyncio.fixture
async def browser():
    """Create a browser instance for testing."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        yield browser
        await browser.close()


@pytest_asyncio.fixture
async def page(browser):
    """Create a new page for each test."""
    context = await browser.new_context()
    page = await context.new_page()
    yield page
    await context.close()


class TestIllustrationEndpoints:
    """Tests for illustration API endpoints via browser."""

    @pytest.mark.asyncio
    async def test_get_story_pages_endpoint(self, page):
        """Test that the story pages endpoint returns valid data."""
        response = await page.goto(f"{TEST_SERVER_URL}/api/stories/flopsy/pages")
        assert response is not None
        content = await response.text()
        assert response.status == 200, f"Expected 200, got {response.status}: {content}"
        data = json.loads(content)

        assert data["story_id"] == "flopsy"
        assert data["title"]
        assert data["total_pages"] == len(data["pages"])
        assert data["total_pages"] > 0
        assert [story_page["page_number"] for story_page in data["pages"]] == list(
            range(1, data["total_pages"] + 1)
        )
        assert all(story_page["text"] for story_page in data["pages"])
        assert all(story_page["word_count"] > 0 for story_page in data["pages"])

    @pytest.mark.asyncio
    async def test_illustration_not_found_returns_404(self, page):
        """Test that missing illustrations return 404."""
        response = await page.goto(
            f"{TEST_SERVER_URL}/api/illustrations/nonexistent/999"
        )

        assert response is not None
        assert response.status == 404
        assert (await response.json())["detail"] == (
            "Illustration not found for story nonexistent page 999"
        )

    @pytest.mark.asyncio
    async def test_animation_not_found_returns_404(self, page):
        """Test that missing animations return 404."""
        response = await page.goto(
            f"{TEST_SERVER_URL}/api/animations/nonexistent/999"
        )

        assert response is not None
        assert response.status == 404
        assert (await response.json())["detail"] == (
            "Animation not found for story nonexistent page 999"
        )

    @pytest.mark.asyncio
    async def test_media_status_endpoint(self, page):
        """Test the media status endpoint."""
        response = await page.goto(
            f"{TEST_SERVER_URL}/api/stories/flopsy/pages/1/media-status"
        )

        assert response is not None
        content = await response.text()
        assert response.status == 200, f"Expected 200, got {response.status}: {content}"
        data = json.loads(content)

        assert data["story_id"] == "flopsy"
        assert data["page_number"] == 1
        assert data["illustration_status"] in {"completed", "not_started"}
        assert data["animation_status"] in {"completed", "not_started"}
        expected_illustration_url = (
            "/api/illustrations/flopsy/1"
            if data["illustration_status"] == "completed"
            else None
        )
        expected_animation_url = (
            "/api/animations/flopsy/1"
            if data["animation_status"] == "completed"
            else None
        )
        assert data["illustration_url"] == expected_illustration_url
        assert data["animation_url"] == expected_animation_url


class TestWordBankEndpoint:
    """Tests for word bank API endpoint via browser."""

    @pytest.mark.asyncio
    async def test_complete_story_with_words(self, page):
        """Test that an unknown user is rejected without mutating the word bank."""
        health = await page.goto(f"{TEST_SERVER_URL}/health")
        assert health is not None
        assert health.status == 200

        response = await page.evaluate("""
            async () => {
                const res = await fetch('/api/stories/flopsy/complete-with-words', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ user_id: -1 })
                });
                return { status: res.status, data: await res.json() };
            }
        """)

        assert response == {
            "status": 404,
            "data": {"detail": "User -1 not found"},
        }


class TestIllustrationGenerationFlow:
    """Tests for the full illustration generation flow."""

    @pytest.mark.skipif(
        not RUN_MEDIA_GENERATION_E2E,
        reason="set RUN_MEDIA_GENERATION_E2E=1 to allow external media generation",
    )
    @pytest.mark.asyncio
    async def test_generate_illustrations_endpoint_returns_status(self, page):
        """Test that the generate illustrations endpoint returns a status."""
        health = await page.goto(f"{TEST_SERVER_URL}/health")
        assert health is not None
        assert health.status == 200

        response = await page.evaluate("""
            async () => {
                const res = await fetch('/api/stories/flopsy/generate-illustrations', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        words_per_page: 50,
                        style: 'children\\'s book cartoon'
                    })
                });
                return { status: res.status, data: await res.json() };
            }
        """)

        assert response["status"] == 200
        assert response["data"]["story_id"] == "flopsy"
        assert response["data"]["total_pages"] > 0
        assert response["data"]["status"] == "started"
        assert response["data"]["message"] == "Generating illustrations in background"


class TestAnimationGenerationFlow:
    """Tests for the animation generation flow."""

    @pytest.mark.asyncio
    async def test_animate_page_endpoint_requires_illustration(self, page):
        """Test that animation endpoint requires illustration first."""
        health = await page.goto(f"{TEST_SERVER_URL}/health")
        assert health is not None
        assert health.status == 200

        response = await page.evaluate("""
            async () => {
                const res = await fetch('/api/stories/flopsy/pages/999/animate', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ duration_seconds: 5 })
                });
                return { status: res.status, data: await res.json() };
            }
        """)

        assert response == {
            "status": 400,
            "data": {
                "detail": "Illustration must be generated first for page 999",
            },
        }

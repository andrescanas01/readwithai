---
active: true
iteration: 1
max_iterations: 30
completion_promise: "STORY ILLUSTRATIONS COMPLETE"
started_at: "2026-01-09T07:54:03Z"
---

# Ralph Loop: Story Illustrations & Knowledge Base Features

## Mission

Implement three new features for ReadWithAI as **separate, testable modules** that do NOT modify the existing tutoring system code.

---

## Feature 1: Story Completion Word Bank

When a user finishes reading a story, add ALL words from that story to the user's `known_words` table.

### Requirements

1. Create `server/app/word_bank.py` module:
   - Function `extract_story_words(story_content: str) -> list[str]` - tokenize and normalize words
   - Function `add_words_to_knowledge_base(user_id: int, words: list[str], source: str = "story_completion") -> int` - bulk add, skip duplicates, return count added
   - Handle edge cases: punctuation, contractions, hyphenated words

2. Create new API endpoint `POST /api/stories/{story_id}/complete-with-words`:
   - Accepts `user_id` in request body
   - Marks story complete
   - Adds all story words to user's known_words
   - Returns `{ "words_added": count, "total_story_words": count }`

3. Unit tests in `server/tests/test_word_bank.py`:
   - Test word extraction with various text formats
   - Test duplicate handling
   - Test bulk insert performance
   - Test API endpoint with mock database

---

## Feature 2: Page Illustrations with Nano Banana

Generate cartoon illustrations for each page/excerpt of a story using Google's Nano Banana (Gemini 2.5 Flash Image).

### Requirements

1. Create `server/app/story_pages.py` module:
   - Function `split_story_into_pages(content: str, words_per_page: int = 50) -> list[dict]`:
     - Split story into page-sized chunks
     - Return `[{"page_number": 1, "text": "...", "word_count": N}, ...]`
   - Preserve sentence boundaries when splitting

2. Create `server/app/illustration_generator.py` module:
   - Class `IllustrationGenerator`:
     - Use Gemini API with model `gemini-2.5-flash-preview-04-17` (supports image output)
     - Method `generate_illustration(page_text: str, story_title: str, style: str = "children's book cartoon") -> bytes`
     - Prompt template for consistent children's book cartoon style
     - Return PNG image bytes
   - Handle rate limiting and errors gracefully

3. Create `server/app/media_storage.py` module:
   - Store generated images in `server/data/illustrations/` directory
   - Naming: `{story_id}_page_{page_number}.png`
   - Function `save_illustration(story_id: str, page_number: int, image_bytes: bytes) -> str` - returns file path
   - Function `get_illustration_path(story_id: str, page_number: int) -> str | None`

4. Create API endpoints:
   - `POST /api/stories/{story_id}/generate-illustrations` - generate all page illustrations (async background task)
   - `GET /api/stories/{story_id}/pages` - return story split into pages with illustration URLs
   - `GET /api/illustrations/{story_id}/{page_number}` - serve illustration image

5. Unit tests in `server/tests/test_illustrations.py`:
   - Test page splitting logic
   - Test illustration generation with mocked Gemini API
   - Test media storage operations
   - Test API endpoints

6. Integration test with **browser automation** (Playwright):
   - Create `server/tests/e2e/test_illustrations_e2e.py`
   - Test that illustrations are generated and displayed correctly
   - Verify image loads in browser

---

## Feature 3: Animated Page Illustrations with Veo 2

Animate page illustrations using Google Veo 2's image-to-video capability.

### Requirements

1. Create `server/app/animation_generator.py` module:
   - Class `AnimationGenerator`:
     - Use Vertex AI or Gemini API for Veo 2 (`veo-2.0-generate-preview`)
     - Method `animate_illustration(image_path: str, page_text: str, duration_seconds: int = 5) -> bytes`
     - Generate motion prompt from page text (e.g., "The bunny hops through the garden" → camera follows bunny hopping)
     - Return MP4 video bytes
   - Handle async generation (Veo can take 30-60 seconds)

2. Extend `server/app/media_storage.py`:
   - Function `save_animation(story_id: str, page_number: int, video_bytes: bytes) -> str`
   - Function `get_animation_path(story_id: str, page_number: int) -> str | None`
   - Store in `server/data/animations/`

3. Create API endpoints:
   - `POST /api/stories/{story_id}/pages/{page_number}/animate` - generate animation for specific page
   - `GET /api/animations/{story_id}/{page_number}` - serve animation video
   - `GET /api/stories/{story_id}/pages/{page_number}/media-status` - check generation status

4. Unit tests in `server/tests/test_animations.py`:
   - Test motion prompt generation from page text
   - Test animation generation with mocked Veo API
   - Test video storage operations

5. Integration test with browser automation:
   - Extend `server/tests/e2e/test_illustrations_e2e.py`
   - Test animation playback in browser
   - Verify video controls work

---

## Technical Specifications

### API Keys Required

```env
# Already have (for tutor):
GEMINI_API_KEY=xxx

# For Veo 2 (same Google Cloud project):
# Veo 2 uses same credentials if enabled in Google Cloud console
```

### Directory Structure

```
server/
├── app/
│   ├── word_bank.py          # Feature 1
│   ├── story_pages.py        # Feature 2
│   ├── illustration_generator.py  # Feature 2
│   ├── animation_generator.py     # Feature 3
│   └── media_storage.py      # Features 2 & 3
├── data/
│   ├── illustrations/        # Generated PNGs
│   └── animations/           # Generated MP4s
└── tests/
    ├── test_word_bank.py
    ├── test_illustrations.py
    ├── test_animations.py
    └── e2e/
        └── test_illustrations_e2e.py
```

### Dependencies to Add

```toml
# server/pyproject.toml
google-genai = ">=1.52.0"  # For Nano Banana
google-cloud-aiplatform = ">=1.40.0"  # For Veo 2
playwright = ">=1.40.0"  # For browser automation tests
pytest-playwright = ">=0.4.0"
```

---

## Implementation Order

1. **Phase 1**: Word Bank (Feature 1)
   - Implement `word_bank.py`
   - Create API endpoint
   - Write unit tests
   - Verify tests pass

2. **Phase 2**: Page Splitting & Illustrations (Feature 2)
   - Implement `story_pages.py`
   - Implement `media_storage.py`
   - Implement `illustration_generator.py`
   - Create API endpoints
   - Write unit tests
   - Write browser automation tests

3. **Phase 3**: Animations (Feature 3)
   - Implement `animation_generator.py`
   - Extend media storage
   - Create API endpoints
   - Write unit tests
   - Extend browser automation tests

---

## Quality Gates

Before outputting completion promise, verify:

- [ ] All unit tests pass (`uv run pytest server/tests/`)
- [ ] Browser automation tests pass (`uv run pytest server/tests/e2e/ --browser chromium`)
- [ ] No modifications to existing tutor code (`main.py`, `tutor.py`, `tutor_controller.py`, `scoring.py`)
- [ ] All new modules have docstrings and type hints
- [ ] API endpoints are documented with FastAPI schemas
- [ ] Error handling is robust (API failures, file I/O errors)
- [ ] Generated media files are properly managed (no orphans)

---

## DO NOT

- Modify `server/app/main.py` WebSocket handler
- Modify `server/app/tutor.py` or `server/app/tutor_controller.py`
- Modify `server/app/scoring.py`
- Try to test by going through an actual reading session (requires audio)
- Skip writing tests
- Hardcode API keys in source files

---

## Completion Promise

When ALL of the following are true:
1. All three features are implemented
2. All unit tests pass
3. All browser automation tests pass
4. No tutor code was modified

Output:

<promise>STORY ILLUSTRATIONS COMPLETE</promise>

---

## Notes

- Use existing database functions from `server/app/database.py` for user/word operations
- Use existing story models from `server/app/models.py`
- The Gemini API key in `.env` should work for Nano Banana
- For Veo 2, may need to enable Vertex AI in Google Cloud console
- If Veo 2 access is not available, document the implementation and mock the tests

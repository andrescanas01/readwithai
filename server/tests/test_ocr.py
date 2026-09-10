"""Unit tests for the OCR module's response parsing.

The Gemini call itself is exercised via the practical validation gate (curl
against a real image). These tests cover the defensive JSON parsing logic.
"""

from app.ocr import _parse_json_response


class TestParseJsonResponse:
    def test_plain_json(self):
        assert _parse_json_response('{"words": ["cat", "dog"]}') == ["cat", "dog"]

    def test_with_markdown_fences(self):
        body = '```json\n{"words": ["cat", "dog"]}\n```'
        assert _parse_json_response(body) == ["cat", "dog"]

    def test_with_bare_fences(self):
        body = '```\n{"words": ["the", "and"]}\n```'
        assert _parse_json_response(body) == ["the", "and"]

    def test_leading_trailing_whitespace(self):
        assert _parse_json_response('   {"words": ["one"]}   ') == ["one"]

    def test_empty_words(self):
        assert _parse_json_response('{"words": []}') == []

    def test_empty_string(self):
        assert _parse_json_response("") == []

    def test_invalid_json_returns_empty(self):
        assert _parse_json_response("not json at all") == []

    def test_missing_words_field(self):
        assert _parse_json_response('{"other": "value"}') == []

    def test_non_dict_root(self):
        assert _parse_json_response("[1, 2, 3]") == []

    def test_non_string_entries_filtered(self):
        body = '{"words": ["cat", 123, null, "dog"]}'
        assert _parse_json_response(body) == ["cat", "dog"]

    def test_words_field_not_list(self):
        assert _parse_json_response('{"words": "cat"}') == []

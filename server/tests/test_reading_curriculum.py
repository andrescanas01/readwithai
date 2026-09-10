"""Constraint checks for the draft catalog; educator review remains a separate gate."""

import pytest
from unittest.mock import AsyncMock

from app.reading_curriculum import (
    SKILLS,
    make_story_plan,
    starter_for_plan,
    validate_planned_text,
)


@pytest.mark.parametrize(
    "skill,topic",
    [(skill, topic) for skill, item in SKILLS.items() for topic in item.texts],
)
def test_starter_matches_its_frozen_plan_and_question_quotes_its_own_story(
    skill, topic
):
    plan = make_story_plan([], skill, topic)
    text = starter_for_plan(plan)
    assert validate_planned_text(text.content, plan) == []
    assert text.evidence in text.content
    assert text.choices[text.answer].lower() in text.evidence.lower()
    assert len(set(text.choices)) == 3


def test_school_known_advanced_word_is_allowed_without_teaching_its_whole_pattern():
    plan = make_story_plan(["dinosaur"])
    assert plan.skill_id == "short_a"
    assert "dinosaur" in plan.familiar_words
    assert "dinosaur" not in plan.target_words
    assert validate_planned_text("The dinosaur sat on a mat. The cat sat.", plan) == []
    assert "unplanned_vocabulary" in validate_planned_text(
        "The dinosaur sat on a mat. The pterosaur sat.", plan
    )


def test_model_cannot_add_unplanned_words_or_dodge_the_budget_with_claimed_metadata():
    plan = make_story_plan([])
    assert "unplanned_vocabulary" in validate_planned_text(
        "The magical cat sat on a mat. The cat sat.", plan
    )
    assert "missing_target_practice" in validate_planned_text(
        "The the the the. The the the the.", plan
    )
    assert "length" in validate_planned_text("The cat sat.", plan)
    constrained = make_story_plan([], max_new_words=1)
    assert "new_word_budget" in validate_planned_text(
        "A cat sat on a mat. The cat sat.", constrained
    )
    with pytest.raises(ValueError, match="does not fit"):
        starter_for_plan(constrained)


@pytest.mark.asyncio
async def test_generation_rejects_invalid_text_after_exactly_the_allowed_attempts(
    monkeypatch,
):
    from app.config import Settings
    from app import story_generator

    monkeypatch.setattr(
        story_generator, "get_settings", lambda: Settings(openai_api_key="test")
    )
    provider = AsyncMock(
        return_value=story_generator.GeneratedStory(
            "Invalid", "The magical dinosaur flew away.", []
        )
    )
    monkeypatch.setattr(story_generator, "generate_story_with_openai", provider)
    with pytest.raises(ValueError, match="No story passed"):
        await story_generator.generate_story(
            [], plan=make_story_plan([]), max_retries=2
        )
    assert provider.await_count == 2


@pytest.mark.asyncio
async def test_generated_new_word_list_is_derived_from_text_not_the_model_claim(
    monkeypatch,
):
    from app.config import Settings
    from app import story_generator

    monkeypatch.setattr(
        story_generator, "get_settings", lambda: Settings(openai_api_key="test")
    )
    provider = AsyncMock(
        return_value=story_generator.GeneratedStory(
            "Cat", "A cat sat on a mat. The cat sat.", ["dragon"]
        )
    )
    monkeypatch.setattr(story_generator, "generate_story_with_openai", provider)
    result = await story_generator.generate_story(
        ["cat"], plan=make_story_plan(["cat"]), max_retries=2
    )
    assert result.new_words == ["mat", "sat"]
    assert provider.await_count == 1


@pytest.mark.asyncio
async def test_provider_failure_uses_remaining_attempt_without_expanding_call_budget(
    monkeypatch,
):
    from app.config import Settings
    from app import story_generator

    monkeypatch.setattr(
        story_generator,
        "get_settings",
        lambda: Settings(openai_api_key="test", gemini_api_key="test"),
    )
    failed = AsyncMock(side_effect=ValueError("invalid format"))
    fallback = AsyncMock(
        return_value=story_generator.GeneratedStory(
            "Cat", "A cat sat on a mat. The cat sat.", []
        )
    )
    monkeypatch.setattr(story_generator, "generate_story_with_gemini", failed)
    monkeypatch.setattr(story_generator, "generate_story_with_openai", fallback)
    result = await story_generator.generate_story(
        [], plan=make_story_plan([]), max_retries=2
    )
    assert result.content == "A cat sat on a mat. The cat sat."
    assert failed.await_count == 1
    assert fallback.await_count == 1

"""Regular route immutability and story/tutor configuration isolation."""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest

from app.config import Settings, get_settings
from app.model_routing import (
    is_regular_tutor_rollout_eligible,
    resolve_realtime_variant,
    resolve_regular_tutor_route,
)


def test_story_models_do_not_follow_tutor_model_changes() -> None:
    first = Settings(
        openai_api_key="test",
        gemini_api_key="gemini",
        regular_tutor_provider="gemini",
        gemini_tutor_model="gemini-3.7-flash",
        gemini_story_model="gemini-3-flash-preview",
        openai_story_model="gpt-4o-mini",
    )
    second = Settings(
        openai_api_key="test",
        gemini_api_key="gemini",
        regular_tutor_provider="gemini",
        gemini_tutor_model="gemini-3.5-flash-lite",
        gemini_story_model=first.gemini_story_model,
        openai_story_model=first.openai_story_model,
    )
    assert second.gemini_story_model == first.gemini_story_model
    assert second.openai_story_model == first.openai_story_model


def test_regular_route_is_stable_per_subject_and_does_not_mutate_settings() -> None:
    settings = Settings(
        openai_api_key="test",
        gemini_api_key="gemini",
        regular_tutor_provider="gemini",
        regular_tutor_experiment_id="regular-v1",
        regular_tutor_experiment_enabled=True,
        regular_tutor_experiment_stage="canary_50",
        regular_tutor_experiment_salt="fixed",
        regular_tutor_luna_weight=0.25,
        regular_tutor_flash_lite_weight=0.25,
    )
    original_model = settings.gemini_tutor_model
    route = resolve_regular_tutor_route(settings, "user-17")
    assert resolve_regular_tutor_route(settings, "user-17") == route
    assert settings.gemini_tutor_model == original_model
    assert (
        len(
            {
                resolve_regular_tutor_route(settings, f"user-{index}").experiment_arm
                for index in range(300)
            }
        )
        == 3
    )


def test_phase3_provider_rollout_is_stable_and_routes_control_to_typed_openai() -> None:
    settings = Settings(
        openai_api_key="test",
        gemini_api_key="gemini",
        regular_tutor_provider="gemini",
        regular_tutor_rollout_id="phase3-gemini-v1",
        regular_tutor_rollout_stage="canary_5",
        regular_tutor_rollout_weight=0.05,
        regular_tutor_rollout_salt="rollout-salt-fixture",
    )
    eligible_subject = next(
        subject
        for index in range(1_000)
        if is_regular_tutor_rollout_eligible(
            settings,
            (subject := f"user-{index}"),
        )
    )
    control_subject = next(
        subject
        for index in range(1_000)
        if not is_regular_tutor_rollout_eligible(
            settings,
            (subject := f"control-{index}"),
        )
    )

    gemini_route = resolve_regular_tutor_route(settings, eligible_subject)
    control_route = resolve_regular_tutor_route(settings, control_subject)

    assert gemini_route.provider == "gemini_interactions"
    assert gemini_route.model == "gemini-3.7-flash"
    assert control_route.provider == "openai_chat"
    assert control_route.model == "gpt-4o-mini"
    assert control_route.experiment_arm == "phase3_openai_control"
    assert gemini_route.rollout_id == control_route.rollout_id == "phase3-gemini-v1"
    assert gemini_route.rollout_stage == control_route.rollout_stage == "canary_5"


def test_regular_challenger_kill_switches_fall_back_without_mutating_settings() -> None:
    base = Settings(
        openai_api_key="test",
        gemini_api_key="gemini",
        regular_tutor_provider="gemini",
        regular_tutor_experiment_id="regular-v1",
        regular_tutor_experiment_enabled=True,
        regular_tutor_experiment_stage="internal",
        regular_tutor_experiment_salt="fixed",
        regular_tutor_luna_weight=0.5,
        regular_tutor_flash_lite_weight=0.5,
    )
    subjects_by_arm: dict[str, str] = {}
    for index in range(1_000):
        subject = f"user-{index}"
        subjects_by_arm.setdefault(
            resolve_regular_tutor_route(base, subject).experiment_arm,
            subject,
        )
        if {"luna_low", "flash_lite_minimal"}.issubset(subjects_by_arm):
            break

    luna_disabled = replace(base, regular_tutor_luna_enabled=False)
    flash_disabled = replace(base, regular_tutor_flash_lite_enabled=False)
    luna_route = resolve_regular_tutor_route(luna_disabled, subjects_by_arm["luna_low"])
    flash_route = resolve_regular_tutor_route(
        flash_disabled,
        subjects_by_arm["flash_lite_minimal"],
    )

    assert luna_route.model == "gemini-3.7-flash"
    assert luna_route.experiment_arm == "luna_low_kill_switch_fallback"
    assert flash_route.model == "gemini-3.7-flash"
    assert flash_route.experiment_arm == "flash_lite_minimal_kill_switch_fallback"
    assert base.regular_tutor_luna_enabled is True
    assert base.regular_tutor_flash_lite_enabled is True


def test_production_openai_model_traffic_requires_safety_identifier_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("APP_ENV", "production")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "false")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ENABLED", "false")
        environment.setenv("MODEL_EVAL_TELEMETRY_ENABLED", "false")
        environment.setenv("OPENAI_ZDR_APPROVED", "true")
        environment.delenv("SAFETY_IDENTIFIER_HMAC_SECRET", raising=False)

        with pytest.raises(RuntimeError, match="SAFETY_IDENTIFIER_HMAC_SECRET"):
            get_settings()
    get_settings.cache_clear()


def test_production_gemini_child_data_traffic_requires_zdr_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("APP_ENV", "production")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
        environment.setenv("ENABLE_REALTIME_TUTORING", "false")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ENABLED", "false")
        environment.setenv("MODEL_EVAL_TELEMETRY_ENABLED", "false")
        environment.setenv("SAFETY_IDENTIFIER_HMAC_SECRET", "fixture-hmac-secret")
        environment.setenv("GEMINI_ZDR_APPROVED", "false")

        with pytest.raises(RuntimeError, match="GEMINI_ZDR_APPROVED"):
            get_settings()
    get_settings.cache_clear()


def test_production_rejects_internal_stage_without_a_restricted_audience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("APP_ENV", "production")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "internal")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "1")
        environment.setenv("SAFETY_IDENTIFIER_HMAC_SECRET", "fixture-secret")
        environment.setenv("OPENAI_ZDR_APPROVED", "true")

        with pytest.raises(RuntimeError, match="restricted non-production audience"):
            get_settings()
    get_settings.cache_clear()


@pytest.mark.parametrize("canary", ["realtime", "regular"])
def test_production_phase1_and_phase3_canaries_require_child_experiment_approval(
    monkeypatch: pytest.MonkeyPatch,
    canary: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("APP_ENV", "production")
        environment.setenv("SAFETY_IDENTIFIER_HMAC_SECRET", "fixture-secret")
        environment.setenv("OPENAI_ZDR_APPROVED", "true")
        environment.setenv("GEMINI_ZDR_APPROVED", "true")
        environment.setenv("CHILD_MODEL_EXPERIMENTS_APPROVED", "false")
        if canary == "realtime":
            environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
            environment.setenv("ENABLE_REALTIME_TUTORING", "true")
            environment.setenv("REALTIME_ROLLOUT_STAGE", "canary_5")
            environment.setenv("REALTIME_ROLLOUT_WEIGHT", "0.05")
            environment.setenv("REALTIME_ROLLOUT_ID", "phase1-v1")
            environment.setenv("REALTIME_ROLLOUT_SALT", "phase1-fixed")
        else:
            environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
            environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", "canary_5")
            environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", "0.05")
            environment.setenv("REGULAR_TUTOR_ROLLOUT_ID", "phase3-v1")
            environment.setenv("REGULAR_TUTOR_ROLLOUT_SALT", "phase3-fixed")
            environment.setenv("ENABLE_REALTIME_TUTORING", "false")

        with pytest.raises(RuntimeError, match="CHILD_MODEL_EXPERIMENTS_APPROVED"):
            get_settings()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("OPENAI_TUTOR_MODEL", "gpt-4o-mini-latest"),
        ("GEMINI_TUTOR_MODEL", "gemini-latest"),
        ("OPENAI_TUTOR_REASONING_EFFORT", "max"),
        ("REGULAR_TUTOR_LUNA_REASONING_EFFORT", "high"),
        ("REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL", "medium"),
        ("TRANSCRIPTION_MODEL", ""),
        ("REALTIME_VOICE", ""),
        ("REALTIME_AUDIO_FORMAT", "audio/pcmu"),
        ("REALTIME_AUDIO_RATE_HZ", "16000"),
        ("REALTIME_PROTOCOL_VERSION", "beta"),
        ("REALTIME_PROMPT_VERSION", ""),
    ],
)
def test_startup_rejects_unpinned_tutor_and_realtime_contract_values(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("OPENAI_TUTOR_MODEL", "gpt-4o-mini")
        environment.setenv("GEMINI_TUTOR_MODEL", "gemini-3.7-flash")
        environment.setenv(name, value)

        with pytest.raises(RuntimeError, match=name):
            get_settings()
    get_settings.cache_clear()


def test_startup_accepts_the_frozen_phase_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("OPENAI_TUTOR_MODEL", "gpt-4o-mini")
        environment.setenv("GEMINI_TUTOR_MODEL", "gemini-3.7-flash")
        environment.setenv("TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe")
        environment.setenv("REALTIME_MODEL", "gpt-realtime-2.1")
        environment.setenv("REALTIME_REASONING_EFFORT", "low")
        environment.setenv("REALTIME_VOICE", "coral")
        environment.setenv("REALTIME_AUDIO_FORMAT", "audio/pcm")
        environment.setenv("REALTIME_AUDIO_RATE_HZ", "24000")
        environment.setenv("REALTIME_PROTOCOL_VERSION", "openai_realtime_ga_2026_05")
        environment.setenv("REALTIME_PROMPT_VERSION", "realtime_prompt_v1_ga")

        settings = get_settings()

    assert settings.realtime_audio_format == "audio/pcm"
    assert settings.realtime_audio_rate_hz == 24000
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("enabled", "stage", "weight", "rollout_id", "salt", "message"),
    [
        (
            True,
            "canary_5",
            "0.25",
            "phase1-v1",
            "fixed",
            "requires REALTIME_ROLLOUT_WEIGHT",
        ),
        (True, "canary_5", "0.05", "", "", "Fractional Realtime rollout"),
        (True, "disabled_validation", "0", "", "", "other than disabled_validation"),
        (False, "full_100", "1", "", "", "Disabled Realtime requires"),
    ],
)
def test_startup_rejects_invalid_phase1_rollout_contract(
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    stage: str,
    weight: str,
    rollout_id: str,
    salt: str,
    message: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", str(enabled).lower())
        environment.setenv("REALTIME_ROLLOUT_STAGE", stage)
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", weight)
        environment.setenv("REALTIME_ROLLOUT_ID", rollout_id)
        environment.setenv("REALTIME_ROLLOUT_SALT", salt)

        with pytest.raises(RuntimeError, match=message):
            get_settings()
    get_settings.cache_clear()


def test_startup_accepts_attributable_phase1_fractional_rollout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "canary_25")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "0.25")
        environment.setenv("REALTIME_ROLLOUT_ID", "phase1-ga-canary-v1")
        environment.setenv("REALTIME_ROLLOUT_SALT", "rollout-salt-fixture")

        settings = get_settings()

    assert settings.realtime_rollout_stage == "canary_25"
    assert settings.realtime_rollout_weight == 0.25
    assert settings.realtime_rollout_id == "phase1-ga-canary-v1"
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("enabled", "stage", "mini_weight", "message"),
    [
        (
            False,
            "disabled_validation",
            "0.5",
            "requires REALTIME_EXPERIMENT_MINI_WEIGHT",
        ),
        (False, "canary_5", "0.05", "Disabled Realtime experiment"),
        (True, "dark_validation", "0.5", "Enabled Realtime experiment"),
        (True, "canary_20", "0.5", "requires REALTIME_EXPERIMENT_MINI_WEIGHT"),
    ],
)
def test_startup_rejects_invalid_phase2_experiment_stage(
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    stage: str,
    mini_weight: str,
    message: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "full_100")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "1")
        environment.setenv("REALTIME_EXPERIMENT_ENABLED", str(enabled).lower())
        environment.setenv("REALTIME_EXPERIMENT_STAGE", stage)
        environment.setenv("REALTIME_EXPERIMENT_ID", "phase2-v1")
        environment.setenv("REALTIME_EXPERIMENT_SALT", "fixed")
        environment.setenv("REALTIME_EXPERIMENT_MINI_WEIGHT", mini_weight)

        with pytest.raises(RuntimeError, match=message):
            get_settings()
    get_settings.cache_clear()


def test_phase2_experiment_requires_completed_phase1_and_server_websocket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "canary_25")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "0.25")
        environment.setenv("REALTIME_ROLLOUT_ID", "phase1-v1")
        environment.setenv("REALTIME_ROLLOUT_SALT", "phase1-fixed")
        environment.setenv("REALTIME_EXPERIMENT_ENABLED", "true")
        environment.setenv("REALTIME_EXPERIMENT_STAGE", "canary_5")
        environment.setenv("REALTIME_EXPERIMENT_ID", "phase2-v1")
        environment.setenv("REALTIME_EXPERIMENT_SALT", "phase2-fixed")
        environment.setenv("REALTIME_EXPERIMENT_MINI_WEIGHT", "0.05")

        with pytest.raises(RuntimeError, match="Phase 1 Realtime rollout"):
            get_settings()
    get_settings.cache_clear()


def test_startup_accepts_phase2_dark_assignment_without_external_mini_traffic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "full_100")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "1")
        environment.setenv("REALTIME_EXPERIMENT_ENABLED", "false")
        environment.setenv("REALTIME_EXPERIMENT_STAGE", "dark_validation")
        environment.setenv("REALTIME_EXPERIMENT_ID", "phase2-dark-v1")
        environment.setenv("REALTIME_EXPERIMENT_SALT", "phase2-fixed")
        environment.setenv("REALTIME_EXPERIMENT_MINI_WEIGHT", "0.5")

        settings = get_settings()

    variants = [
        resolve_realtime_variant(settings, f"phase2-dark-{index}")
        for index in range(200)
    ]
    assert {variant.model for variant in variants} == {"gpt-realtime-2.1"}
    assert {variant.candidate_experiment_arm for variant in variants} == {
        "control_full",
        "mini",
    }
    get_settings.cache_clear()


def test_startup_accepts_attributable_phase2_canary_20(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("ENABLE_REALTIME_TUTORING", "true")
        environment.setenv("REALTIME_ROLLOUT_STAGE", "full_100")
        environment.setenv("REALTIME_ROLLOUT_WEIGHT", "1")
        environment.setenv("REALTIME_EXPERIMENT_ENABLED", "true")
        environment.setenv("REALTIME_EXPERIMENT_STAGE", "canary_20")
        environment.setenv("REALTIME_EXPERIMENT_ID", "phase2-canary-v1")
        environment.setenv("REALTIME_EXPERIMENT_SALT", "phase2-fixed")
        environment.setenv("REALTIME_EXPERIMENT_MINI_WEIGHT", "0.2")
        environment.setenv("CHILD_MODEL_EXPERIMENTS_APPROVED", "true")
        environment.setenv("OPENAI_ZDR_APPROVED", "true")

        settings = get_settings()

    assert settings.realtime_experiment_stage == "canary_20"
    assert settings.realtime_experiment_mini_weight == 0.2
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("provider", "stage", "weight", "rollout_id", "salt", "luna_weight", "message"),
    [
        (
            "gemini",
            "canary_5",
            "0.25",
            "phase3-v1",
            "fixed",
            "0",
            "requires REGULAR_TUTOR_ROLLOUT_WEIGHT",
        ),
        ("gemini", "canary_5", "0.05", "", "", "0", "Fractional Regular tutor rollout"),
        (
            "gemini",
            "disabled_validation",
            "0",
            "",
            "",
            "0",
            "other than disabled_validation",
        ),
        ("openai", "full_100", "1", "", "", "0", "REGULAR_TUTOR_PROVIDER=openai"),
        (
            "gemini",
            "canary_25",
            "0.25",
            "phase3-v1",
            "fixed",
            "0.1",
            "Disabled Phase 4 experiment",
        ),
    ],
)
def test_startup_rejects_invalid_phase3_rollout_contract(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    stage: str,
    weight: str,
    rollout_id: str,
    salt: str,
    luna_weight: str,
    message: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", provider)
        environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", stage)
        environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", weight)
        environment.setenv("REGULAR_TUTOR_ROLLOUT_ID", rollout_id)
        environment.setenv("REGULAR_TUTOR_ROLLOUT_SALT", salt)
        environment.setenv("REGULAR_TUTOR_LUNA_WEIGHT", luna_weight)
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_WEIGHT", "0")

        with pytest.raises(RuntimeError, match=message):
            get_settings()
    get_settings.cache_clear()


def test_startup_accepts_attributable_phase3_fractional_rollout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", "canary_50")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", "0.5")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_ID", "phase3-gemini-v1")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_SALT", "rollout-salt-fixture")
        environment.setenv("REGULAR_TUTOR_LUNA_WEIGHT", "0")
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_WEIGHT", "0")

        settings = get_settings()

    assert settings.regular_tutor_rollout_stage == "canary_50"
    assert settings.regular_tutor_rollout_weight == 0.5
    assert settings.regular_tutor_rollout_id == "phase3-gemini-v1"
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("enabled", "experiment_stage", "luna_weight", "flash_weight", "message"),
    [
        (False, "canary_5", "0", "0", "Disabled Phase 4 experiment"),
        (False, "disabled_validation", "0.05", "0", "Disabled Phase 4 experiment"),
        (True, "disabled_validation", "0", "0", "other than disabled_validation"),
        (True, "canary_5", "0.1", "0.1", "requires REGULAR_TUTOR_LUNA_WEIGHT"),
    ],
)
def test_startup_rejects_invalid_phase4_stage_contract(
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    experiment_stage: str,
    luna_weight: str,
    flash_weight: str,
    message: str,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", "full_100")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", "1")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ENABLED", str(enabled).lower())
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_STAGE", experiment_stage)
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ID", "phase4-v1")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_SALT", "fixed")
        environment.setenv("REGULAR_TUTOR_LUNA_WEIGHT", luna_weight)
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_WEIGHT", flash_weight)

        with pytest.raises(RuntimeError, match=message):
            get_settings()
    get_settings.cache_clear()


def test_phase4_experiment_requires_attribution_and_completed_phase3_rollout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", "canary_50")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", "0.5")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_ID", "phase3-v1")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_SALT", "phase3-fixed")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ENABLED", "true")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_STAGE", "canary_5")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ID", "phase4-v1")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_SALT", "phase4-fixed")
        environment.setenv("REGULAR_TUTOR_LUNA_WEIGHT", "0.05")
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_WEIGHT", "0")

        with pytest.raises(RuntimeError, match="Phase 3 Regular tutor rollout"):
            get_settings()
    get_settings.cache_clear()


def test_startup_accepts_attributable_phase4_canary_and_preserves_arm_labels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "gemini")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_STAGE", "full_100")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_WEIGHT", "1")
        environment.setenv("REGULAR_TUTOR_ROLLOUT_ID", "phase3-full-v1")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ENABLED", "true")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_STAGE", "canary_20")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_ID", "phase4-v1")
        environment.setenv("REGULAR_TUTOR_EXPERIMENT_SALT", "phase4-fixed")
        environment.setenv("REGULAR_TUTOR_LUNA_WEIGHT", "0.1")
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_WEIGHT", "0.1")
        environment.setenv("REGULAR_TUTOR_LUNA_REASONING_EFFORT", "medium")
        environment.setenv("REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL", "low")
        environment.setenv("CHILD_MODEL_EXPERIMENTS_APPROVED", "true")
        environment.setenv("OPENAI_ZDR_APPROVED", "true")
        environment.setenv("GEMINI_ZDR_APPROVED", "true")

        settings = get_settings()

    routes = {}
    for index in range(1_000):
        route = resolve_regular_tutor_route(
            settings,
            f"phase4-user-{index}",
        )
        routes[route.experiment_arm] = route
    assert settings.regular_tutor_experiment_stage == "canary_20"
    assert settings.regular_tutor_luna_reasoning_effort == "medium"
    assert settings.regular_tutor_flash_lite_thinking_level == "low"
    assert {
        "gemini_3_7_control",
        "luna_medium_rescue",
        "flash_lite_low_rescue",
    } <= set(routes)
    assert routes["luna_medium_rescue"].reasoning_or_thinking_level == "medium"
    assert routes["flash_lite_low_rescue"].reasoning_or_thinking_level == "low"
    assert all(
        resolve_regular_tutor_route(settings, f"phase4-user-{index}").experiment_stage
        == "canary_20"
        for index in range(20)
    )
    get_settings.cache_clear()


def test_legacy_tutor_model_resolves_once_to_documented_destination(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("REGULAR_TUTOR_PROVIDER", "openai")
        environment.setenv("TUTOR_MODEL", "gpt-4o-mini")
        environment.delenv("OPENAI_TUTOR_MODEL", raising=False)
        environment.setenv("GEMINI_TUTOR_MODEL", "gemini-3.7-flash")
        caplog.set_level(logging.WARNING, logger="app.config")

        settings = get_settings()

    assert settings.openai_tutor_model == "gpt-4o-mini"
    assert "normalized_destination=OPENAI_TUTOR_MODEL" in caplog.text
    assert "fixture-key" not in caplog.text
    get_settings.cache_clear()


def test_regular_tutor_reliability_settings_are_typed_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    with monkeypatch.context() as environment:
        environment.setenv("OPENAI_API_KEY", "fixture-key")
        environment.setenv("APP_ENVIRONMENT", "development")
        environment.setenv("REGULAR_TUTOR_POLICY_VERSION", "candidate_v1")
        environment.setenv("REGULAR_TUTOR_TIMEOUT_SECONDS", "8")
        environment.setenv("REGULAR_TUTOR_CIRCUIT_FAILURE_THRESHOLD", "3")
        environment.setenv("REGULAR_TUTOR_CIRCUIT_RECOVERY_SECONDS", "12.5")

        settings = get_settings()

    assert settings.regular_tutor_policy_version == "candidate_v1"
    assert settings.regular_tutor_timeout_seconds == 8.0
    assert settings.regular_tutor_circuit_failure_threshold == 3
    assert settings.regular_tutor_circuit_recovery_seconds == 12.5
    get_settings.cache_clear()

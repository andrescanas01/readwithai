"""Typed runtime configuration for the reading tutor backend."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_REALTIME_MODELS = {"gpt-realtime-2.1", "gpt-realtime-2.1-mini"}
_REALTIME_EFFORTS = {"low", "medium", "high"}
_REALTIME_VOICES = {"coral"}
_REALTIME_AUDIO_FORMATS = {"audio/pcm"}
_REALTIME_AUDIO_RATES_HZ = {24000}
_REALTIME_PROTOCOL_VERSIONS = {"openai_realtime_ga_2026_05"}
_REALTIME_PROMPT_VERSIONS = {"realtime_prompt_v1_ga"}
_REALTIME_ROLLOUT_STAGES = {
    "disabled_validation",
    "internal",
    "canary_5",
    "canary_25",
    "full_100",
}
_REALTIME_EXPERIMENT_STAGES = {
    "disabled_validation",
    "dark_validation",
    "internal",
    "canary_5",
    "canary_20",
    "canary_50",
    "selected_default",
}
_REALTIME_TRANSCRIPTION_MODELS = {"gpt-4o-mini-transcribe", "whisper-1"}
_GEMINI_THINKING_LEVELS = {"minimal", "low", "medium", "high"}
_FLASH_LITE_EXPERIMENT_THINKING_LEVELS = {"minimal", "low"}
_OPENAI_REASONING_EFFORTS = {"low", "medium"}
_REGULAR_PROVIDERS = {"gemini", "openai"}
_REGULAR_ROLLOUT_STAGES = {
    "disabled_validation",
    "dark_validation",
    "internal",
    "canary_5",
    "canary_25",
    "canary_50",
    "full_100",
}
_REGULAR_EXPERIMENT_STAGES = {
    "disabled_validation",
    "dark_validation",
    "internal",
    "canary_5",
    "canary_20",
    "canary_50",
}
_OPENAI_TUTOR_MODELS = {"gpt-4o-mini"}
_GEMINI_TUTOR_MODELS = {"gemini-3.7-flash"}
_REGULAR_TUTOR_POLICY_VERSIONS = {"baseline", "candidate_v1"}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off", ""}:
        return False
    raise RuntimeError(f"{name} must be a boolean")


def _env_float(
    name: str,
    default: float,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    raw = os.getenv(name)
    try:
        value = default if raw is None else float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if minimum is not None and value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise RuntimeError(f"{name} must be at most {maximum}")
    return value


def _env_int(
    name: str, default: int, *, minimum: int | None = None, maximum: int | None = None
) -> int:
    raw = os.getenv(name)
    try:
        value = default if raw is None else int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if minimum is not None and value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise RuntimeError(f"{name} must be at most {maximum}")
    return value


def _choice(name: str, value: str, allowed: set[str]) -> str:
    if value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise RuntimeError(f"{name} must be one of: {choices}")
    return value


@dataclass(frozen=True)
class Settings:
    """Startup-validated configuration. Instances are immutable and concurrency-safe."""

    openai_api_key: str
    gemini_api_key: Optional[str] = None
    supabase_url: Optional[str] = None
    supabase_anon_key: Optional[str] = None
    supabase_service_role_key: Optional[str] = None
    app_environment: str = "development"

    # Regular tutor. Story generation has deliberately separate model settings.
    regular_tutor_provider: str = "openai"
    openai_tutor_model: str = "gpt-4o-mini"
    openai_tutor_reasoning_effort: str = "low"
    gemini_tutor_model: str = "gemini-3.7-flash"
    gemini_tutor_thinking_level: str = "medium"
    openai_story_model: str = "gpt-4o-mini"
    gemini_story_model: str = "gemini-3-flash-preview"
    regular_tutor_rollout_id: str = ""
    regular_tutor_rollout_stage: str = "full_100"
    regular_tutor_rollout_weight: float = 1.0
    regular_tutor_rollout_salt: str = ""
    regular_tutor_experiment_id: str = ""
    regular_tutor_experiment_salt: str = ""
    regular_tutor_experiment_enabled: bool = False
    regular_tutor_experiment_stage: str = "disabled_validation"
    regular_tutor_luna_weight: float = 0.0
    regular_tutor_flash_lite_weight: float = 0.0
    regular_tutor_luna_reasoning_effort: str = "low"
    regular_tutor_flash_lite_thinking_level: str = "minimal"
    regular_tutor_luna_enabled: bool = True
    regular_tutor_flash_lite_enabled: bool = True
    regular_tutor_policy_version: str = "baseline"
    regular_tutor_timeout_seconds: float = 8.0
    regular_tutor_circuit_failure_threshold: int = 3
    regular_tutor_circuit_recovery_seconds: float = 10.0

    transcription_model: str = "gpt-4o-mini-transcribe"

    # Local audio/ASR diagnostics.
    enable_audio_enhancement: bool = False
    enable_asr_replay_recording: bool = False
    asr_replay_dir: str = "data/asr_replays"

    # Azure Speech Services.
    azure_speech_key: Optional[str] = None
    azure_speech_region: str = "eastus"
    azure_pronunciation_enabled: bool = False
    azure_timeout_seconds: float = 2.0

    # Released OpenAI Realtime protocol configuration.
    enable_realtime_tutoring: bool = False
    realtime_model: str = "gpt-realtime-2.1"
    realtime_reasoning_effort: str = "low"
    realtime_voice: str = "coral"
    realtime_audio_format: str = "audio/pcm"
    realtime_audio_rate_hz: int = 24000
    realtime_protocol_version: str = "openai_realtime_ga_2026_05"
    realtime_prompt_version: str = "realtime_prompt_v1_ga"
    realtime_max_duration_seconds: float = 45.0
    realtime_max_turns: int = 5
    realtime_session_config_timeout_seconds: float = 5.0
    realtime_client_secret_ttl_seconds: int = 60
    realtime_client_secret_rate_limit: int = 5
    realtime_disable_local_asr: bool = False
    realtime_disable_azure: bool = True
    realtime_client_side: bool = False
    realtime_rollout_id: str = ""
    realtime_rollout_stage: str = "disabled_validation"
    realtime_rollout_weight: float = 0.0
    realtime_rollout_salt: str = ""
    realtime_experiment_id: str = ""
    realtime_experiment_enabled: bool = False
    realtime_experiment_stage: str = "disabled_validation"
    realtime_experiment_mini_weight: float = 0.0
    realtime_experiment_salt: str = ""
    realtime_full_enabled: bool = True
    realtime_mini_enabled: bool = True

    # Content-free model-evaluation telemetry and child-data gates.
    model_eval_telemetry_enabled: bool = False
    model_eval_sample_rate: float = 0.0
    safety_identifier_hmac_secret: Optional[str] = None
    openai_zdr_approved: bool = False
    gemini_zdr_approved: bool = False
    child_model_experiments_approved: bool = False

    # Graphiti memory.
    memory_enabled: bool = False
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "readwithai_dev"

    @property
    def supabase_enabled(self) -> bool:
        return bool(
            self.supabase_url
            and (self.supabase_service_role_key or self.supabase_anon_key)
        )

    @property
    def azure_enabled(self) -> bool:
        return bool(self.azure_speech_key and self.azure_pronunciation_enabled)


def _resolve_model_settings(gemini_key: str | None) -> tuple[str, str, str, str, str]:
    """Resolve modern settings once, retaining the legacy TUTOR_MODEL bridge."""

    legacy = os.getenv("TUTOR_MODEL")
    openai_tutor = os.getenv("OPENAI_TUTOR_MODEL")
    gemini_tutor = os.getenv("GEMINI_TUTOR_MODEL")

    if legacy:
        if legacy.startswith("gemini-") and not gemini_tutor:
            gemini_tutor = legacy
            destination = "GEMINI_TUTOR_MODEL"
        elif not openai_tutor:
            openai_tutor = legacy
            destination = "OPENAI_TUTOR_MODEL"
        else:
            destination = (
                "GEMINI_TUTOR_MODEL"
                if legacy.startswith("gemini-")
                else "OPENAI_TUTOR_MODEL"
            )
        logger.warning(
            "TUTOR_MODEL is deprecated; normalized_destination=%s",
            destination,
        )

    openai_tutor = openai_tutor or "gpt-4o-mini"
    gemini_tutor = gemini_tutor or "gemini-3.7-flash"
    provider_default = "gemini" if gemini_key else "openai"
    provider = _choice(
        "REGULAR_TUTOR_PROVIDER",
        os.getenv("REGULAR_TUTOR_PROVIDER", provider_default).strip().lower(),
        _REGULAR_PROVIDERS,
    )
    if provider == "gemini" and not gemini_key:
        raise RuntimeError("REGULAR_TUTOR_PROVIDER=gemini requires GEMINI_API_KEY")

    # Preserve the pre-upgrade effective story models unless explicitly overridden.
    openai_story = os.getenv("OPENAI_STORY_MODEL", "gpt-4o-mini")
    gemini_story = os.getenv("GEMINI_STORY_MODEL", "gemini-3-flash-preview")
    return provider, openai_tutor, gemini_tutor, openai_story, gemini_story


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and validate environment configuration once per process."""

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set")

    gemini_key = os.getenv("GEMINI_API_KEY")
    provider, openai_tutor, gemini_tutor, openai_story, gemini_story = (
        _resolve_model_settings(gemini_key)
    )
    openai_tutor = _choice(
        "OPENAI_TUTOR_MODEL", openai_tutor.strip(), _OPENAI_TUTOR_MODELS
    )
    gemini_tutor = _choice(
        "GEMINI_TUTOR_MODEL", gemini_tutor.strip(), _GEMINI_TUTOR_MODELS
    )
    app_environment = os.getenv("APP_ENV", "development").strip().lower()

    realtime_model = _choice(
        "REALTIME_MODEL",
        os.getenv("REALTIME_MODEL", "gpt-realtime-2.1").strip(),
        _REALTIME_MODELS,
    )
    realtime_effort = _choice(
        "REALTIME_REASONING_EFFORT",
        os.getenv("REALTIME_REASONING_EFFORT", "low").strip().lower(),
        _REALTIME_EFFORTS,
    )
    realtime_voice = _choice(
        "REALTIME_VOICE",
        os.getenv("REALTIME_VOICE", "coral").strip(),
        _REALTIME_VOICES,
    )
    realtime_audio_format = _choice(
        "REALTIME_AUDIO_FORMAT",
        os.getenv("REALTIME_AUDIO_FORMAT", "audio/pcm").strip(),
        _REALTIME_AUDIO_FORMATS,
    )
    realtime_audio_rate_hz = _env_int("REALTIME_AUDIO_RATE_HZ", 24000, minimum=1)
    if realtime_audio_rate_hz not in _REALTIME_AUDIO_RATES_HZ:
        choices = ", ".join(str(value) for value in sorted(_REALTIME_AUDIO_RATES_HZ))
        raise RuntimeError(f"REALTIME_AUDIO_RATE_HZ must be one of: {choices}")
    realtime_protocol_version = _choice(
        "REALTIME_PROTOCOL_VERSION",
        os.getenv("REALTIME_PROTOCOL_VERSION", "openai_realtime_ga_2026_05").strip(),
        _REALTIME_PROTOCOL_VERSIONS,
    )
    realtime_prompt_version = _choice(
        "REALTIME_PROMPT_VERSION",
        os.getenv("REALTIME_PROMPT_VERSION", "realtime_prompt_v1_ga").strip(),
        _REALTIME_PROMPT_VERSIONS,
    )
    transcription_model = _choice(
        "TRANSCRIPTION_MODEL",
        os.getenv("TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe").strip(),
        _REALTIME_TRANSCRIPTION_MODELS,
    )
    gemini_thinking = _choice(
        "GEMINI_TUTOR_THINKING_LEVEL",
        os.getenv("GEMINI_TUTOR_THINKING_LEVEL", "medium").strip().lower(),
        _GEMINI_THINKING_LEVELS,
    )
    openai_effort = _choice(
        "OPENAI_TUTOR_REASONING_EFFORT",
        os.getenv("OPENAI_TUTOR_REASONING_EFFORT", "low").strip().lower(),
        _OPENAI_REASONING_EFFORTS,
    )
    regular_tutor_policy_version = _choice(
        "REGULAR_TUTOR_POLICY_VERSION",
        os.getenv("REGULAR_TUTOR_POLICY_VERSION", "baseline").strip().lower(),
        _REGULAR_TUTOR_POLICY_VERSIONS,
    )

    regular_rollout_stage = _choice(
        "REGULAR_TUTOR_ROLLOUT_STAGE",
        os.getenv(
            "REGULAR_TUTOR_ROLLOUT_STAGE",
            "full_100" if provider == "gemini" else "disabled_validation",
        )
        .strip()
        .lower(),
        _REGULAR_ROLLOUT_STAGES,
    )
    regular_rollout_weight = _env_float(
        "REGULAR_TUTOR_ROLLOUT_WEIGHT",
        1.0 if provider == "gemini" else 0.0,
        minimum=0.0,
        maximum=1.0,
    )
    regular_rollout_id = os.getenv("REGULAR_TUTOR_ROLLOUT_ID", "").strip()
    regular_rollout_salt = os.getenv("REGULAR_TUTOR_ROLLOUT_SALT", "").strip()
    if provider == "openai" and (
        regular_rollout_stage != "disabled_validation" or regular_rollout_weight != 0.0
    ):
        raise RuntimeError(
            "REGULAR_TUTOR_PROVIDER=openai requires "
            "REGULAR_TUTOR_ROLLOUT_STAGE=disabled_validation and "
            "REGULAR_TUTOR_ROLLOUT_WEIGHT=0"
        )
    if provider == "gemini" and regular_rollout_stage == "disabled_validation":
        raise RuntimeError(
            "REGULAR_TUTOR_PROVIDER=gemini requires a rollout stage other than "
            "disabled_validation"
        )
    regular_stage_weights = {
        "dark_validation": 0.0,
        "internal": 1.0,
        "canary_5": 0.05,
        "canary_25": 0.25,
        "canary_50": 0.50,
        "full_100": 1.0,
    }
    expected_regular_weight = regular_stage_weights.get(regular_rollout_stage)
    if (
        provider == "gemini"
        and expected_regular_weight is not None
        and regular_rollout_weight != expected_regular_weight
    ):
        raise RuntimeError(
            f"REGULAR_TUTOR_ROLLOUT_STAGE={regular_rollout_stage} requires "
            f"REGULAR_TUTOR_ROLLOUT_WEIGHT={expected_regular_weight:g}"
        )
    if 0.0 < regular_rollout_weight < 1.0 and (
        not regular_rollout_id or not regular_rollout_salt
    ):
        raise RuntimeError(
            "Fractional Regular tutor rollout requires REGULAR_TUTOR_ROLLOUT_ID "
            "and REGULAR_TUTOR_ROLLOUT_SALT"
        )

    enable_realtime = _env_bool("ENABLE_REALTIME_TUTORING")
    realtime_rollout_stage = _choice(
        "REALTIME_ROLLOUT_STAGE",
        os.getenv(
            "REALTIME_ROLLOUT_STAGE",
            "full_100" if enable_realtime else "disabled_validation",
        )
        .strip()
        .lower(),
        _REALTIME_ROLLOUT_STAGES,
    )
    realtime_rollout_weight = _env_float(
        "REALTIME_ROLLOUT_WEIGHT",
        1.0 if enable_realtime else 0.0,
        minimum=0.0,
        maximum=1.0,
    )
    realtime_rollout_id = os.getenv("REALTIME_ROLLOUT_ID", "").strip()
    realtime_rollout_salt = os.getenv("REALTIME_ROLLOUT_SALT", "").strip()
    if not enable_realtime and (
        realtime_rollout_stage != "disabled_validation"
        or realtime_rollout_weight != 0.0
    ):
        raise RuntimeError(
            "Disabled Realtime requires REALTIME_ROLLOUT_STAGE=disabled_validation "
            "and REALTIME_ROLLOUT_WEIGHT=0"
        )
    if enable_realtime and realtime_rollout_stage == "disabled_validation":
        raise RuntimeError(
            "Enabled Realtime requires a rollout stage other than disabled_validation"
        )
    expected_stage_weights = {
        "internal": 1.0,
        "canary_5": 0.05,
        "canary_25": 0.25,
        "full_100": 1.0,
    }
    expected_rollout_weight = expected_stage_weights.get(realtime_rollout_stage)
    if (
        enable_realtime
        and expected_rollout_weight is not None
        and realtime_rollout_weight != expected_rollout_weight
    ):
        raise RuntimeError(
            f"REALTIME_ROLLOUT_STAGE={realtime_rollout_stage} requires "
            f"REALTIME_ROLLOUT_WEIGHT={expected_rollout_weight:g}"
        )
    if 0.0 < realtime_rollout_weight < 1.0 and (
        not realtime_rollout_id or not realtime_rollout_salt
    ):
        raise RuntimeError(
            "Fractional Realtime rollout requires REALTIME_ROLLOUT_ID and "
            "REALTIME_ROLLOUT_SALT"
        )

    realtime_client_side = _env_bool("REALTIME_CLIENT_SIDE")
    realtime_full_enabled = _env_bool("REALTIME_FULL_ENABLED", True)
    realtime_mini_enabled = _env_bool("REALTIME_MINI_ENABLED", True)
    realtime_experiment_enabled = _env_bool("REALTIME_EXPERIMENT_ENABLED")
    realtime_experiment_stage = _choice(
        "REALTIME_EXPERIMENT_STAGE",
        os.getenv(
            "REALTIME_EXPERIMENT_STAGE",
            "internal" if realtime_experiment_enabled else "disabled_validation",
        )
        .strip()
        .lower(),
        _REALTIME_EXPERIMENT_STAGES,
    )
    realtime_mini_weight = _env_float(
        "REALTIME_EXPERIMENT_MINI_WEIGHT", 0.0, minimum=0.0, maximum=1.0
    )
    if not realtime_experiment_enabled and realtime_experiment_stage not in {
        "disabled_validation",
        "dark_validation",
    }:
        raise RuntimeError(
            "Disabled Realtime experiment requires "
            "REALTIME_EXPERIMENT_STAGE=disabled_validation or dark_validation"
        )
    if realtime_experiment_enabled and realtime_experiment_stage in {
        "disabled_validation",
        "dark_validation",
    }:
        raise RuntimeError(
            "Enabled Realtime experiment requires an internal, canary, or selected stage"
        )
    realtime_experiment_stage_weights = {
        "disabled_validation": 0.0,
        "dark_validation": 0.50,
        "internal": 0.50,
        "canary_5": 0.05,
        "canary_20": 0.20,
        "canary_50": 0.50,
    }
    expected_realtime_experiment_weight = realtime_experiment_stage_weights.get(
        realtime_experiment_stage
    )
    if realtime_experiment_stage == "selected_default":
        valid_realtime_experiment_weight = realtime_mini_weight in {0.0, 1.0}
    else:
        valid_realtime_experiment_weight = bool(
            expected_realtime_experiment_weight is not None
            and abs(realtime_mini_weight - expected_realtime_experiment_weight) <= 1e-12
        )
    if not valid_realtime_experiment_weight:
        expected_label = (
            "0 or 1"
            if realtime_experiment_stage == "selected_default"
            else f"{expected_realtime_experiment_weight:g}"
        )
        raise RuntimeError(
            f"REALTIME_EXPERIMENT_STAGE={realtime_experiment_stage} requires "
            f"REALTIME_EXPERIMENT_MINI_WEIGHT={expected_label}"
        )
    if realtime_experiment_stage != "disabled_validation" and (
        not enable_realtime
        or realtime_rollout_stage != "full_100"
        or realtime_rollout_weight != 1.0
    ):
        raise RuntimeError(
            "Phase 2 experiment requires the Phase 1 Realtime rollout to be full_100"
        )
    if realtime_experiment_stage != "disabled_validation" and realtime_client_side:
        raise RuntimeError(
            "Phase 2 experiment requires server WebSocket transport "
            "(REALTIME_CLIENT_SIDE=false)"
        )
    if (
        realtime_experiment_stage != "disabled_validation"
        and realtime_model != "gpt-realtime-2.1"
    ):
        raise RuntimeError(
            "Phase 2 experiment requires gpt-realtime-2.1 as the configured control"
        )
    if realtime_experiment_stage == "dark_validation" and not realtime_full_enabled:
        raise RuntimeError(
            "Phase 2 dark validation requires the full control arm enabled"
        )
    regular_experiment_enabled = _env_bool("REGULAR_TUTOR_EXPERIMENT_ENABLED")
    regular_experiment_stage = _choice(
        "REGULAR_TUTOR_EXPERIMENT_STAGE",
        os.getenv(
            "REGULAR_TUTOR_EXPERIMENT_STAGE",
            "dark_validation" if regular_experiment_enabled else "disabled_validation",
        )
        .strip()
        .lower(),
        _REGULAR_EXPERIMENT_STAGES,
    )
    regular_luna_weight = _env_float(
        "REGULAR_TUTOR_LUNA_WEIGHT", 0.0, minimum=0.0, maximum=1.0
    )
    regular_flash_lite_weight = _env_float(
        "REGULAR_TUTOR_FLASH_LITE_WEIGHT", 0.0, minimum=0.0, maximum=1.0
    )
    regular_challenger_weight = regular_luna_weight + regular_flash_lite_weight
    regular_luna_effort = _choice(
        "REGULAR_TUTOR_LUNA_REASONING_EFFORT",
        os.getenv("REGULAR_TUTOR_LUNA_REASONING_EFFORT", "low").strip().lower(),
        _OPENAI_REASONING_EFFORTS,
    )
    regular_flash_lite_thinking = _choice(
        "REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL",
        os.getenv(
            "REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL",
            "minimal",
        )
        .strip()
        .lower(),
        _FLASH_LITE_EXPERIMENT_THINKING_LEVELS,
    )
    if regular_challenger_weight > 1.0:
        raise RuntimeError(
            "REGULAR_TUTOR_LUNA_WEIGHT + REGULAR_TUTOR_FLASH_LITE_WEIGHT must be <= 1"
        )
    if not regular_experiment_enabled and (
        regular_experiment_stage != "disabled_validation"
        or regular_challenger_weight != 0.0
    ):
        raise RuntimeError(
            "Disabled Phase 4 experiment requires "
            "REGULAR_TUTOR_EXPERIMENT_STAGE=disabled_validation and zero challenger weights"
        )
    if regular_experiment_enabled and regular_experiment_stage == "disabled_validation":
        raise RuntimeError(
            "Enabled Phase 4 experiment requires a stage other than disabled_validation"
        )
    regular_experiment_stage_weights = {
        "dark_validation": 0.0,
        "internal": 1.0,
        "canary_5": 0.05,
        "canary_20": 0.20,
        "canary_50": 0.50,
    }
    expected_regular_experiment_weight = regular_experiment_stage_weights.get(
        regular_experiment_stage
    )
    if (
        regular_experiment_enabled
        and expected_regular_experiment_weight is not None
        and abs(regular_challenger_weight - expected_regular_experiment_weight) > 1e-12
    ):
        raise RuntimeError(
            f"REGULAR_TUTOR_EXPERIMENT_STAGE={regular_experiment_stage} requires "
            "REGULAR_TUTOR_LUNA_WEIGHT + REGULAR_TUTOR_FLASH_LITE_WEIGHT="
            f"{expected_regular_experiment_weight:g}"
        )
    if regular_experiment_enabled and provider != "gemini":
        raise RuntimeError("Phase 4 experiment requires REGULAR_TUTOR_PROVIDER=gemini")
    if regular_experiment_enabled and regular_rollout_weight < 1.0:
        raise RuntimeError(
            "Phase 4 experiment requires the Phase 3 Regular tutor rollout "
            "to be full_100"
        )

    realtime_experiment_id = os.getenv("REALTIME_EXPERIMENT_ID", "").strip()
    realtime_experiment_salt = os.getenv("REALTIME_EXPERIMENT_SALT", "").strip()
    regular_experiment_id = os.getenv("REGULAR_TUTOR_EXPERIMENT_ID", "").strip()
    regular_experiment_salt = os.getenv("REGULAR_TUTOR_EXPERIMENT_SALT", "").strip()
    if (
        realtime_experiment_enabled or realtime_experiment_stage == "dark_validation"
    ) and (not realtime_experiment_id or not realtime_experiment_salt):
        raise RuntimeError(
            "Active or dark Realtime experiment requires REALTIME_EXPERIMENT_ID and "
            "REALTIME_EXPERIMENT_SALT"
        )
    if regular_experiment_enabled and (
        not regular_experiment_id or not regular_experiment_salt
    ):
        raise RuntimeError(
            "Enabled Phase 4 experiment requires REGULAR_TUTOR_EXPERIMENT_ID and "
            "REGULAR_TUTOR_EXPERIMENT_SALT"
        )

    safety_secret = os.getenv("SAFETY_IDENTIFIER_HMAC_SECRET") or None
    openai_zdr = _env_bool("OPENAI_ZDR_APPROVED")
    gemini_zdr = _env_bool("GEMINI_ZDR_APPROVED")
    child_experiments = _env_bool("CHILD_MODEL_EXPERIMENTS_APPROVED")

    if app_environment == "production" and any(
        stage == "internal"
        for stage in (
            realtime_rollout_stage,
            realtime_experiment_stage,
            regular_rollout_stage,
            regular_experiment_stage,
        )
    ):
        raise RuntimeError(
            "Internal rollout stages require a separately restricted non-production audience"
        )
    production_canary_traffic = bool(
        (enable_realtime and realtime_rollout_stage in {"canary_5", "canary_25"})
        or (
            provider == "gemini"
            and regular_rollout_stage in {"canary_5", "canary_25", "canary_50"}
        )
    )
    if (
        app_environment == "production"
        and production_canary_traffic
        and not child_experiments
    ):
        raise RuntimeError(
            "Production model canaries require CHILD_MODEL_EXPERIMENTS_APPROVED=true"
        )

    experimental_traffic = bool(
        (realtime_experiment_enabled and realtime_mini_weight)
        or (
            regular_experiment_enabled
            and (regular_luna_weight or regular_flash_lite_weight)
        )
    )
    if experimental_traffic and not child_experiments:
        raise RuntimeError(
            "Experimental model weights require CHILD_MODEL_EXPERIMENTS_APPROVED=true"
        )
    if realtime_experiment_enabled and realtime_mini_weight and not openai_zdr:
        raise RuntimeError(
            "Realtime experimental traffic requires OPENAI_ZDR_APPROVED=true"
        )
    if regular_experiment_enabled and regular_luna_weight and not openai_zdr:
        raise RuntimeError(
            "GPT-5.6 Luna experimental traffic requires OPENAI_ZDR_APPROVED=true"
        )
    if regular_experiment_enabled and regular_flash_lite_weight and not gemini_zdr:
        raise RuntimeError(
            "Gemini Flash-Lite experimental traffic requires GEMINI_ZDR_APPROVED=true"
        )
    production_openai_model_traffic = bool(
        enable_realtime
        or provider == "openai"
        or (provider == "gemini" and regular_rollout_weight < 1.0)
        or (regular_experiment_enabled and regular_luna_weight)
    )
    if (
        app_environment == "production"
        and production_openai_model_traffic
        and not safety_secret
    ):
        raise RuntimeError(
            "Production OpenAI model traffic requires SAFETY_IDENTIFIER_HMAC_SECRET"
        )
    if (
        app_environment == "production"
        and _env_bool("MODEL_EVAL_TELEMETRY_ENABLED")
        and not safety_secret
    ):
        raise RuntimeError(
            "Production model telemetry requires SAFETY_IDENTIFIER_HMAC_SECRET"
        )
    if (
        app_environment == "production"
        and production_openai_model_traffic
        and not openai_zdr
    ):
        raise RuntimeError(
            "Production OpenAI child-data model traffic requires OPENAI_ZDR_APPROVED=true"
        )
    production_gemini_model_traffic = bool(
        (provider == "gemini" and regular_rollout_weight > 0.0)
        or (regular_experiment_enabled and regular_flash_lite_weight)
    )
    if (
        app_environment == "production"
        and production_gemini_model_traffic
        and not gemini_zdr
    ):
        raise RuntimeError(
            "Production Gemini child-data model traffic requires GEMINI_ZDR_APPROVED=true"
        )

    return Settings(
        openai_api_key=api_key,
        gemini_api_key=gemini_key,
        supabase_url=os.getenv("SUPABASE_URL"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        app_environment=app_environment,
        regular_tutor_provider=provider,
        openai_tutor_model=openai_tutor,
        openai_tutor_reasoning_effort=openai_effort,
        gemini_tutor_model=gemini_tutor,
        gemini_tutor_thinking_level=gemini_thinking,
        openai_story_model=openai_story,
        gemini_story_model=gemini_story,
        regular_tutor_rollout_id=regular_rollout_id,
        regular_tutor_rollout_stage=regular_rollout_stage,
        regular_tutor_rollout_weight=regular_rollout_weight,
        regular_tutor_rollout_salt=regular_rollout_salt,
        regular_tutor_experiment_id=regular_experiment_id,
        regular_tutor_experiment_salt=regular_experiment_salt,
        regular_tutor_experiment_enabled=regular_experiment_enabled,
        regular_tutor_experiment_stage=regular_experiment_stage,
        regular_tutor_luna_weight=regular_luna_weight,
        regular_tutor_flash_lite_weight=regular_flash_lite_weight,
        regular_tutor_luna_reasoning_effort=regular_luna_effort,
        regular_tutor_flash_lite_thinking_level=regular_flash_lite_thinking,
        regular_tutor_luna_enabled=_env_bool("REGULAR_TUTOR_LUNA_ENABLED", True),
        regular_tutor_flash_lite_enabled=_env_bool(
            "REGULAR_TUTOR_FLASH_LITE_ENABLED", True
        ),
        regular_tutor_policy_version=regular_tutor_policy_version,
        regular_tutor_timeout_seconds=_env_float(
            "REGULAR_TUTOR_TIMEOUT_SECONDS", 8.0, minimum=0.1, maximum=60.0
        ),
        regular_tutor_circuit_failure_threshold=_env_int(
            "REGULAR_TUTOR_CIRCUIT_FAILURE_THRESHOLD", 3, minimum=1, maximum=20
        ),
        regular_tutor_circuit_recovery_seconds=_env_float(
            "REGULAR_TUTOR_CIRCUIT_RECOVERY_SECONDS",
            10.0,
            minimum=0.1,
            maximum=300.0,
        ),
        transcription_model=transcription_model,
        enable_audio_enhancement=_env_bool("ENABLE_AUDIO_ENHANCEMENT"),
        enable_asr_replay_recording=_env_bool("ENABLE_ASR_REPLAY_RECORDING"),
        asr_replay_dir=os.getenv("ASR_REPLAY_DIR", "data/asr_replays"),
        azure_speech_key=os.getenv("AZURE_SPEECH_KEY"),
        azure_speech_region=os.getenv("AZURE_SPEECH_REGION", "eastus"),
        azure_pronunciation_enabled=_env_bool("AZURE_PRONUNCIATION_ENABLED"),
        azure_timeout_seconds=_env_float("AZURE_TIMEOUT_SECONDS", 2.0, minimum=0.1),
        enable_realtime_tutoring=enable_realtime,
        realtime_model=realtime_model,
        realtime_reasoning_effort=realtime_effort,
        realtime_voice=realtime_voice,
        realtime_audio_format=realtime_audio_format,
        realtime_audio_rate_hz=realtime_audio_rate_hz,
        realtime_protocol_version=realtime_protocol_version,
        realtime_prompt_version=realtime_prompt_version,
        realtime_max_duration_seconds=_env_float(
            "REALTIME_MAX_DURATION_SECONDS", 45.0, minimum=1.0
        ),
        realtime_max_turns=_env_int("REALTIME_MAX_TURNS", 5, minimum=1),
        realtime_session_config_timeout_seconds=_env_float(
            "REALTIME_SESSION_CONFIG_TIMEOUT_SECONDS", 5.0, minimum=0.5
        ),
        realtime_client_secret_ttl_seconds=_env_int(
            "REALTIME_CLIENT_SECRET_TTL_SECONDS", 60, minimum=10, maximum=7200
        ),
        realtime_client_secret_rate_limit=_env_int(
            "REALTIME_CLIENT_SECRET_RATE_LIMIT", 5, minimum=1, maximum=120
        ),
        realtime_disable_local_asr=_env_bool("REALTIME_DISABLE_LOCAL_ASR"),
        realtime_disable_azure=_env_bool("REALTIME_DISABLE_AZURE", True),
        realtime_client_side=realtime_client_side,
        realtime_rollout_id=realtime_rollout_id,
        realtime_rollout_stage=realtime_rollout_stage,
        realtime_rollout_weight=realtime_rollout_weight,
        realtime_rollout_salt=realtime_rollout_salt,
        realtime_experiment_id=realtime_experiment_id,
        realtime_experiment_enabled=realtime_experiment_enabled,
        realtime_experiment_stage=realtime_experiment_stage,
        realtime_experiment_mini_weight=realtime_mini_weight,
        realtime_experiment_salt=realtime_experiment_salt,
        realtime_full_enabled=realtime_full_enabled,
        realtime_mini_enabled=realtime_mini_enabled,
        model_eval_telemetry_enabled=_env_bool("MODEL_EVAL_TELEMETRY_ENABLED"),
        model_eval_sample_rate=_env_float(
            "MODEL_EVAL_SAMPLE_RATE", 0.0, minimum=0.0, maximum=1.0
        ),
        safety_identifier_hmac_secret=safety_secret,
        openai_zdr_approved=openai_zdr,
        gemini_zdr_approved=gemini_zdr,
        child_model_experiments_approved=child_experiments,
        memory_enabled=_env_bool("MEMORY_ENABLED"),
        neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
        neo4j_password=os.getenv("NEO4J_PASSWORD", "readwithai_dev"),
    )


__all__ = ["Settings", "get_settings"]

"""Strict observer input: absent evidence is unknown, never an invented success."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Alias = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Seconds = Annotated[float, Field(ge=0, le=3600, allow_inf_nan=False)]
Support = Literal["none", "helped", "unknown"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HelpObservation(Record):
    episode_id: Alias
    match_id: Alias | None
    help_end_observed: bool
    target_seconds: Seconds | None
    next_word_seconds: Seconds | None
    additional_hint: bool | None
    imitation_only: bool | None
    manual_advance: bool | None
    caregiver_support: Support
    scorable: bool | None

    @model_validator(mode="after")
    def observed_times(self) -> HelpObservation:
        if not self.help_end_observed and (
            self.target_seconds is not None or self.next_word_seconds is not None
        ):
            raise ValueError("Recovery timing needs an observed audible-help end")
        if self.next_word_seconds is not None and (
            self.target_seconds is None or self.next_word_seconds < self.target_seconds
        ):
            raise ValueError("Next-word time must follow target-word time")
        return self


class InterruptionObservation(Record):
    interruption_id: Alias
    recovered_seconds: Seconds | None
    audio_or_scoring_while_disconnected: bool | None
    exact_checkpoint_restored: bool | None


class SessionObservation(Record):
    session_id: Alias
    family_id: Alias
    build_id: Alias
    variant: Literal["baseline", "candidate"]
    visit: Literal["new", "returning"]
    start_status: Literal["started", "not_started", "unknown"]
    observed_seconds: Seconds
    start_seconds: Seconds | None
    start_assistance: Support
    nonstart_reason: (
        Literal[
            "declined",
            "permission",
            "device",
            "connection",
            "app_error",
            "other",
            "unknown",
        ]
        | None
    )
    task_assistance_count: Annotated[int, Field(ge=0, le=1000)] | None
    owned_tracks_after_exit: Annotated[int, Field(ge=0, le=100)] | None
    late_playback_after_exit: bool | None
    summary_matches_records: bool | None
    outside_learning_in_sync: bool | None
    help_episodes: list[HelpObservation]
    interruptions: list[InterruptionObservation]

    @model_validator(mode="after")
    def coherent_start(self) -> SessionObservation:
        if self.start_status == "started":
            if self.start_seconds is None or self.nonstart_reason is not None:
                raise ValueError(
                    "A confirmed start requires its time and no non-start reason"
                )
            if self.start_seconds > self.observed_seconds:
                raise ValueError("Start cannot occur after observation ends")
        elif self.start_seconds is not None or self.nonstart_reason is None:
            raise ValueError(
                "A missing/unobserved start needs a reason and no invented start time"
            )
        for field, key in (
            (self.help_episodes, "episode_id"),
            (self.interruptions, "interruption_id"),
        ):
            identities = [getattr(row, key) for row in field]
            if len(identities) != len(set(identities)):
                raise ValueError("Duplicate episode/interruption identifiers")
        return self


class CaseObservation(Record):
    case_id: Alias
    evidence_class: Literal[
        "isolated_journey",
        "browser_fixture",
        "repository",
        "physical_device",
        "educator_review",
        "authorized_provider",
    ]
    status: Literal["passed", "failed", "blocked", "not_run"]
    artifact: str | None

    @model_validator(mode="after")
    def require_artifact(self) -> CaseObservation:
        if self.status != "not_run" and not self.artifact:
            raise ValueError(
                "A case result needs an evidence artifact, not just a pass assertion"
            )
        return self


class ObservationBatch(Record):
    version: Literal["reading-experience-v1"]
    contract_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    cohort_id: Alias
    evidence_kind: Literal["synthetic", "adult_simulation", "family_observation"]
    sessions: list[SessionObservation]
    controlled_cases: list[CaseObservation]

    @model_validator(mode="after")
    def unique_observations(self) -> ObservationBatch:
        sessions = [row.session_id for row in self.sessions]
        cases = [(row.case_id, row.evidence_class) for row in self.controlled_cases]
        if len(sessions) != len(set(sessions)) or len(cases) != len(set(cases)):
            raise ValueError("Duplicate session or controlled-case evidence")
        matches = [
            (session.family_id, session.variant, episode.match_id)
            for session in self.sessions
            for episode in session.help_episodes
            if episode.match_id is not None
        ]
        if len(matches) != len(set(matches)):
            raise ValueError(
                "A family/match/variant can have only one recovery episode"
            )
        for variant in ("baseline", "candidate"):
            if (
                len({row.build_id for row in self.sessions if row.variant == variant})
                > 1
            ):
                raise ValueError(
                    "Do not pool different builds within an evaluation arm"
                )
        return self

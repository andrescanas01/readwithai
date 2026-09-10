"""Measurement integrity: missing, assisted and repeated evidence cannot inflate KPIs."""

import hashlib
import json
import subprocess
import sys
import uuid
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import database, models, reading_practice, reading_progress
from app.reading_practice_evidence import word_evidence
from app.stories import get_story
from evals.reading_experience import (
    analyze,
    practice_snapshot,
    read_practice_snapshot,
    template,
)
from evals.reading_experience_schema import ObservationBatch


def episode(identity="help1", **changes):
    return {
        "episode_id": identity,
        "match_id": identity,
        "help_end_observed": True,
        "target_seconds": 7.0,
        "next_word_seconds": 15.0,
        "additional_hint": False,
        "imitation_only": False,
        "manual_advance": False,
        "caregiver_support": "none",
        "scorable": True,
        **changes,
    }


def session(identity="session1", **changes):
    return {
        "session_id": identity,
        "family_id": "family1",
        "build_id": "build1",
        "variant": "candidate",
        "visit": "returning",
        "start_status": "started",
        "observed_seconds": 180.0,
        "start_seconds": 40.0,
        "start_assistance": "none",
        "nonstart_reason": None,
        "task_assistance_count": 0,
        "owned_tracks_after_exit": 0,
        "late_playback_after_exit": False,
        "summary_matches_records": None,
        "outside_learning_in_sync": None,
        "help_episodes": [],
        "interruptions": [],
        **changes,
    }


def batch(sessions=None, **changes):
    return ObservationBatch.model_validate(
        {
            **template("synthetic", "measurement-contract-test"),
            "sessions": sessions or [],
            **changes,
        }
    )


def test_empty_packet_is_pending_with_null_metrics_and_all_required_evidence_missing(
    tmp_path,
):
    report = analyze(batch(), tmp_path)
    assert report["controlled_matrix"]["denominator"] == 32
    assert report["controlled_matrix"]["numerator"] == 0
    assert report["controlled_matrix"]["complete"] is False
    assert report["controlled_matrix"]["status_counts"] == {"not_run": 32}
    assert report["arms"]["candidate"]["recovery"]["rate"] is None
    assert report["arms"]["candidate"]["starts"]["returning_p90_seconds"] is None
    assert report["paired_recovery"]["family_weighted_change_percentage_points"] is None
    assert report["decision"] == "defer_conclusions_pending_complete_evidence"


def test_nonstarters_and_assisted_starts_remain_in_the_offered_start_denominator(
    tmp_path,
):
    rows = [
        session("quick"),
        session(
            "assisted",
            start_seconds=120.0,
            start_assistance="helped",
            task_assistance_count=2,
        ),
        session(
            "denied",
            start_status="not_started",
            start_seconds=None,
            nonstart_reason="permission",
        ),
        session(
            "unobserved",
            start_status="unknown",
            start_seconds=None,
            nonstart_reason="unknown",
            task_assistance_count=None,
            owned_tracks_after_exit=None,
            late_playback_after_exit=None,
        ),
    ]
    report = analyze(batch(rows), tmp_path)
    start = report["arms"]["candidate"]["starts"]
    assert start["status"] == {"started": 2, "not_started": 1, "unknown": 1}
    assert start["returning_unassisted_within_target"] == {
        "numerator": 1,
        "denominator": 4,
        "rate": 0.25,
    }
    assert start["returning_p90_seconds"] == 112.0
    assert start["returning_unassisted_p90_seconds"] == 40.0
    assert start["task_assistance_count"] == 2
    assert start["task_assistance_unknown_sessions"] == 1
    assert report["arms"]["candidate"]["exit_integrity"]["track_audits_unknown"] == 1
    assert report["observed_failures"] == ["returning_start_p90_seconds"]


def test_recovery_counts_only_independent_target_and_next_word_inside_frozen_window(
    tmp_path,
):
    observations = [
        episode("boundary"),
        episode("late", next_word_seconds=15.001),
        episode("hint", additional_hint=True),
        episode("imitated", imitation_only=True),
        episode("adult", caregiver_support="helped"),
        episode("unclear", scorable=False),
        episode("unknown", additional_hint=None),
        episode("manual", manual_advance=True),
        episode("next_missing", next_word_seconds=None),
    ]
    report = analyze(batch([session(help_episodes=observations)]), tmp_path)
    recovery = report["arms"]["candidate"]["recovery"]
    assert recovery["numerator"] == 1
    assert recovery["denominator"] == 9
    assert recovery["rate"] == 1 / 9
    assert recovery["unscorable"] == recovery["unknown_evidence"] == 1
    assert (
        recovery["additional_hint"]
        == recovery["imitation_only"]
        == recovery["caregiver_help"]
        == 1
    )
    assert recovery["manual_advance"] == 1
    assert report["paired_recovery"]["unmatched_episode_blocks"] == 9


def test_matched_recovery_weights_families_equally_instead_of_frequent_users(tmp_path):
    rows = [
        session(
            "f1base",
            variant="baseline",
            build_id="old",
            help_episodes=[
                episode(str(index), next_word_seconds=20.0) for index in range(3)
            ],
        ),
        session("f1new", help_episodes=[episode(str(index)) for index in range(3)]),
        session(
            "f2base",
            family_id="family2",
            variant="baseline",
            build_id="old",
            help_episodes=[episode()],
        ),
        session(
            "f2new",
            family_id="family2",
            help_episodes=[episode(next_word_seconds=20.0)],
        ),
        session("unpaired", family_id="family3", help_episodes=[episode()]),
    ]
    report = analyze(batch(rows), tmp_path)["paired_recovery"]
    assert report["matched_episode_pairs"] == 4
    assert report["families_with_pairs"] == 2
    assert report["unmatched_episode_blocks"] == 1
    assert report["family_weighted_change_percentage_points"] == 0.0
    assert report["descriptive_family_bootstrap_95_interval"] == (-100.0, 100.0)


@pytest.mark.parametrize(
    "mutation",
    [
        {"start_seconds": float("nan")},
        {"start_seconds": -1.0},
        {"start_seconds": 181.0},
        {"start_status": "not_started", "nonstart_reason": "permission"},
        {"owned_tracks_after_exit": -1},
        {"summary_matches_records": "true"},
        {"help_episodes": [episode(), episode()]},
        {"help_episodes": [episode(target_seconds=10.0, next_word_seconds=9.0)]},
        {"help_episodes": [episode(help_end_observed=False)]},
    ],
)
def test_impossible_or_coerced_observer_evidence_is_rejected(mutation):
    with pytest.raises(ValidationError):
        batch([session(**mutation)])


def test_duplicate_rows_matches_and_mixed_builds_cannot_inflate_comparison():
    for rows in (
        [session(), session()],
        [
            session("one", help_episodes=[episode()]),
            session("two", help_episodes=[episode()]),
        ],
        [session("one"), session("two", build_id="another-build")],
    ):
        with pytest.raises(ValidationError):
            batch(rows)


def test_matrix_requires_real_artifacts_and_exact_contract_without_cross_kind_substitution(
    tmp_path,
):
    pending = template("synthetic", "case-artifacts")
    with pytest.raises(ValueError, match="contract changed"):
        analyze(batch(contract_sha256="0" * 64), tmp_path)
    completed = deepcopy(pending)
    completed["controlled_cases"][0].update(status="passed", artifact="evidence.txt")
    with pytest.raises(FileNotFoundError):
        analyze(ObservationBatch.model_validate(completed), tmp_path)
    evidence = b"Isolated test output: new-family no-import journey passed."
    (tmp_path / "evidence.txt").write_bytes(evidence)
    report = analyze(ObservationBatch.model_validate(completed), tmp_path)
    assert report["controlled_matrix"]["numerator"] == 1
    assert report["controlled_matrix"]["complete"] is False
    row = next(
        item
        for item in report["controlled_matrix"]["cases"]
        if item["case_id"] == "new_family_start"
    )
    assert row["artifact_sha256"] == hashlib.sha256(evidence).hexdigest()
    completed["controlled_cases"][0]["evidence_class"] = "physical_device"
    with pytest.raises(ValueError, match="Unknown case or evidence class"):
        analyze(ObservationBatch.model_validate(completed), tmp_path)
    completed["controlled_cases"][0].update(
        evidence_class="isolated_journey", artifact="../outside.txt"
    )
    (tmp_path.parent / "outside.txt").write_text(
        "outside the selected artifact directory"
    )
    with pytest.raises(ValueError, match="inside the evidence root"):
        analyze(ObservationBatch.model_validate(completed), tmp_path)


def test_observed_integrity_failures_override_good_start_and_recovery_numbers(tmp_path):
    observation = session(
        owned_tracks_after_exit=1,
        late_playback_after_exit=True,
        outside_learning_in_sync=False,
        summary_matches_records=False,
        interruptions=[
            {
                "interruption_id": "drop",
                "recovered_seconds": 3.0,
                "audio_or_scoring_while_disconnected": True,
                "exact_checkpoint_restored": False,
            }
        ],
    )
    result = analyze(batch([observation]), tmp_path)
    assert result["decision"] == "fix_observed_failures"
    assert set(result["observed_failures"]) == {
        "exit_integrity.live_tracks",
        "exit_integrity.late_playback",
        "interruptions.unsafe_audio_or_scoring",
        "interruptions.checkpoint_mismatches",
        "summary_matches_records",
        "outside_learning_in_sync",
    }


def test_keep_decision_requires_family_pairs_complete_case_evidence_and_known_audits(
    tmp_path,
):
    rows = []
    for index in range(8):
        for variant in ("baseline", "candidate"):
            rows.append(
                session(
                    f"{variant}{index}",
                    family_id=f"family{index}",
                    variant=variant,
                    build_id=variant,
                    summary_matches_records=True,
                    outside_learning_in_sync=True,
                    help_episodes=[
                        episode(
                            next_word_seconds=20.0 if variant == "baseline" else 10.0
                        )
                    ],
                )
            )
    evidence = tmp_path / "artificial-case-proof.txt"
    evidence.write_text(
        "Artificial input for analyzer branch testing, not real passed checks."
    )
    packet = template("family_observation", "artificial-schema-test")
    packet["sessions"] = rows
    for row in packet["controlled_cases"]:
        row.update(status="passed", artifact=evidence.name)
    result = analyze(ObservationBatch.model_validate(packet), tmp_path)
    assert result["decision"] == "keep_candidate_for_next_observation"
    assert (
        result["paired_recovery"]["family_weighted_change_percentage_points"] == 100.0
    )
    assert result["kpis"]["formative_family_pairs"]["actual"] == 8
    packet["evidence_kind"] = "synthetic"
    simulated = analyze(ObservationBatch.model_validate(packet), tmp_path)
    assert simulated["kpis"]["formative_family_pairs"]["actual"] == 0
    assert simulated["decision"] == "defer_conclusions_pending_complete_evidence"
    packet["evidence_kind"] = "family_observation"
    packet["sessions"][1]["owned_tracks_after_exit"] = None
    unknown = analyze(ObservationBatch.model_validate(packet), tmp_path)
    assert unknown["decision"] == "defer_conclusions_pending_complete_evidence"


def complete(user_id, story_id, kinds=None, reread=False):
    story = get_story(str(story_id))
    lease = reading_progress.acquire_attempt(
        user_id, story, str(uuid.uuid4()), reread=reread
    )
    for index, kind in enumerate(kinds or ["independent"] * len(story.words)):
        reading_progress.record_outcome(
            lease, event_id=str(uuid.uuid4()), word_index=index, kind=kind
        )
    reading_progress.release_attempt(lease)
    return lease.checkpoint.attempt_id


@pytest.fixture
def review_cohort(sample_user, monkeypatch):
    now = [datetime(2026, 9, 7, 12, tzinfo=timezone.utc)]
    monkeypatch.setattr(reading_practice, "_now", lambda: now[0])
    monkeypatch.setattr(reading_progress, "utc_now", lambda: now[0].isoformat())
    story = models.create_user_story(
        sample_user.id, "Evidence fixture", "Cat mat sat dog.", []
    )
    complete(sample_user.id, story.id, ["manual"] * 4)
    for words in (["cat", "mat", "sat"], ["dog"]):
        result = reading_practice.start_practice(
            sample_user.id, words, "retry", str(uuid.uuid4())
        )
        complete(sample_user.id, result["story_id"])
    return sample_user.id, now


def test_snapshot_keeps_missing_unstarted_manual_and_repeated_reviews_in_denominator(
    review_cohort,
):
    user_id, now = review_cohort
    models.add_known_words(user_id, ["dinosaur"], "dashboard_manual")
    now[0] += timedelta(hours=24)
    later = reading_practice.start_practice(
        user_id, ["cat", "mat"], "day1", str(uuid.uuid4())
    )
    first = complete(user_id, later["story_id"], ["independent", "manual"])
    reading_practice.save_parent_observation(user_id, first, caregiver_support="none")
    reading_practice.start_practice(user_id, ["sat"], "day1", str(uuid.uuid4()))
    reread = complete(user_id, later["story_id"], reread=True)
    reading_practice.save_parent_observation(user_id, reread, caregiver_support="none")
    with database.get_db() as conn:
        conn.execute("BEGIN")
        result = practice_snapshot(conn, [user_id], now[0])
    day = result["reviews"]["day1"]
    assert day["confirmed_independent_per_due_word"] == {
        "numerator": 1,
        "denominator": 4,
        "rate": 0.25,
    }
    assert (
        day["counts"]["round_not_created"]
        == day["counts"]["round_created_not_started"]
        == 1
    )
    assert day["counts"]["pending_within_window"] == 2
    assert day["raw_target_outcomes"] == {"independent": 1, "manual": 1}
    assert (
        result["reviews"]["day7"]["confirmed_independent_per_due_word"]["rate"] is None
    )
    assert models.get_known_words(user_id) == ["dinosaur"]
    now[0] += timedelta(days=7)
    with database.get_db() as conn:
        result = practice_snapshot(conn, [user_id], now[0])
    assert result["reviews"]["day7"]["counts"]["missed_window_no_start"] == 4
    assert result["reviews"]["day1"]["counts"]["missed_window_no_start"] == 2


def test_timing_facts_remain_visible_without_parent_support_after_manual_reading(
    review_cohort,
):
    user_id, now = review_cohort
    now[0] += timedelta(hours=25)
    later = reading_practice.start_practice(user_id, ["cat"], "day1", str(uuid.uuid4()))
    attempt_id = complete(user_id, later["story_id"], ["manual"])
    evidence = reading_practice.learning_summary(user_id, attempt_id)["practice"][
        "word_evidence"
    ][0]
    assert evidence["elapsed_hours"] == evidence["started_elapsed_hours"] == 25.0
    assert evidence["in_window"] is True
    assert evidence["qualified"] is False
    assert evidence["exclusions"] == ["caregiver_support_unknown", "observed_manual"]


def test_help_in_another_attempt_after_review_started_prevents_independence_claim(
    review_cohort,
):
    user_id, now = review_cohort
    now[0] += timedelta(hours=24)
    later = reading_practice.start_practice(user_id, ["cat"], "day1", str(uuid.uuid4()))
    lease = reading_progress.acquire_attempt(
        user_id, get_story(str(later["story_id"])), "review"
    )
    reading_progress.renew_attempt(lease, started=True)
    now[0] += timedelta(minutes=2)
    other = models.create_user_story(user_id, "Other reading", "Cat.", [])
    other_lease = reading_progress.acquire_attempt(
        user_id, get_story(str(other.id)), "other"
    )
    reading_progress.record_outcome(
        other_lease, event_id=str(uuid.uuid4()), word_index=0, kind="help"
    )
    reading_progress.release_attempt(other_lease)
    now[0] += timedelta(seconds=10)
    reading_progress.record_outcome(
        lease, event_id=str(uuid.uuid4()), word_index=0, kind="independent"
    )
    reading_progress.release_attempt(lease)
    result = reading_practice.save_parent_observation(
        user_id, lease.checkpoint.attempt_id, caregiver_support="none"
    )
    assert result["practice"]["independent_delayed_words"] == []
    assert result["practice"]["word_evidence"][0]["exclusions"] == [
        "recent_model_or_help"
    ]


def test_read_only_export_is_cohort_scoped_and_cannot_create_or_modify_a_database(
    review_cohort, tmp_path
):
    user_id, _ = review_cohort
    other = models.create_user("not-enrolled", "test-hash")
    other_story = models.create_user_story(other.id, "Outside cohort", "Private.", [])
    complete(other.id, other_story.id)
    before = database.DATABASE_PATH.read_bytes()
    report = read_practice_snapshot(database.DATABASE_PATH, [user_id])
    assert database.DATABASE_PATH.read_bytes() == before
    assert report["cohort_users"] == 1
    assert report["attempts"]["completed_attempts"] == 3
    serialized = json.dumps(report)
    assert all(
        value not in serialized
        for value in ("not-enrolled", "Private", "Evidence fixture", '"cat"')
    )
    with pytest.raises(ValueError, match="does not exist"):
        read_practice_snapshot(database.DATABASE_PATH, [99999])
    missing = tmp_path / "does-not-exist.db"
    with pytest.raises(FileNotFoundError):
        read_practice_snapshot(missing, [user_id])
    assert not missing.exists()


def test_nonstarted_review_reports_missing_evidence_instead_of_a_perfect_empty_result(
    review_cohort,
):
    user_id, _ = review_cohort
    with database.get_db() as conn:
        evidence = word_evidence(
            conn, user_id=user_id, word="cat", stage="day1", attempt=None
        )
    assert evidence["qualified"] is False
    assert evidence["in_window"] is None
    assert evidence["outcomes"] == {}
    assert set(evidence["exclusions"]) == {
        "not_started",
        "incomplete",
        "caregiver_support_unknown",
        "no_word_observation",
    }


def test_cli_analyzes_pending_packet_and_refuses_to_overwrite_existing_results(
    tmp_path,
):
    source = tmp_path / "observations.json"
    source.write_text(json.dumps(template("synthetic", "cli-check")))
    output = tmp_path / "report.json"
    command = [
        sys.executable,
        "-m",
        "evals.reading_experience",
        "analyze",
        "--observations",
        str(source),
        "--evidence-root",
        str(tmp_path),
        "--output",
        str(output),
    ]
    first = subprocess.run(
        command, cwd=Path(__file__).parents[1], capture_output=True, text=True
    )
    assert first.returncode == 0, first.stderr
    before = output.read_bytes()
    assert json.loads(before)["controlled_matrix"]["status_counts"] == {"not_run": 32}
    repeated = subprocess.run(
        command, cwd=Path(__file__).parents[1], capture_output=True, text=True
    )
    assert repeated.returncode != 0
    assert "File exists" in repeated.stderr
    assert output.read_bytes() == before

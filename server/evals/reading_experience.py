"""Offline reading-experience measurement; no provider calls or database writes."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean
from typing import Any

from app.reading_practice_evidence import (
    EVIDENCE_VERSION,
    REVIEW_WINDOWS,
    first_started_attempt,
    word_evidence,
)

from .reading_experience_schema import (
    HelpObservation,
    ObservationBatch,
    SessionObservation,
)
from .statistics import bootstrap_interval, percentile

CONTRACT_PATH = Path(__file__).parent / "manifests" / "reading_experience_v1.json"


def contract() -> tuple[dict[str, Any], str]:
    raw = CONTRACT_PATH.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def rate(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }


def recovered(episode: HelpObservation, seconds: float) -> bool:
    return (
        episode.help_end_observed
        and episode.scorable is True
        and episode.target_seconds is not None
        and episode.next_word_seconds is not None
        and episode.target_seconds <= seconds
        and episode.next_word_seconds <= seconds
        and episode.additional_hint is False
        and episode.imitation_only is False
        and episode.manual_advance is False
        and episode.caregiver_support == "none"
    )


def arm_metrics(
    sessions: list[SessionObservation], targets: dict[str, Any]
) -> dict[str, Any]:
    returning = [row for row in sessions if row.visit == "returning"]
    times = [row.start_seconds for row in returning if row.start_seconds is not None]
    unassisted = [
        row.start_seconds
        for row in returning
        if row.start_seconds is not None and row.start_assistance == "none"
    ]
    episodes = [episode for row in sessions for episode in row.help_episodes]
    interruptions = [episode for row in sessions for episode in row.interruptions]

    def audited_bool(field: str) -> dict[str, Any]:
        values = [getattr(row, field) for row in sessions]
        return {
            **rate(
                sum(value is True for value in values),
                sum(value is not None for value in values),
            ),
            "unknown": sum(value is None for value in values),
            "all_sessions": len(values),
        }

    return {
        "sessions": len(sessions),
        "families": len({row.family_id for row in sessions}),
        "builds": sorted({row.build_id for row in sessions}),
        "starts": {
            "offered": len(sessions),
            "status": dict(Counter(row.start_status for row in sessions)),
            "nonstart_reasons": dict(
                Counter(row.nonstart_reason for row in sessions if row.nonstart_reason)
            ),
            "returning_offered": len(returning),
            "returning_starters": len(times),
            "returning_p90_seconds": percentile(times, 90),
            "returning_unassisted_starters": len(unassisted),
            "returning_unassisted_p90_seconds": percentile(unassisted, 90),
            "returning_unassisted_within_target": rate(
                sum(
                    seconds <= targets["returning_start_p90_seconds"]
                    for seconds in unassisted
                ),
                len(returning),
            ),
            "task_assistance_count": sum(
                row.task_assistance_count or 0 for row in sessions
            ),
            "task_assistance_unknown_sessions": sum(
                row.task_assistance_count is None for row in sessions
            ),
        },
        "recovery": {
            **rate(
                sum(
                    recovered(row, targets["recovery_window_seconds"])
                    for row in episodes
                ),
                len(episodes),
            ),
            "unscorable": sum(row.scorable is False for row in episodes),
            "unknown_evidence": sum(
                not row.help_end_observed
                or row.scorable is None
                or row.additional_hint is None
                or row.imitation_only is None
                or row.manual_advance is None
                or row.caregiver_support == "unknown"
                for row in episodes
            ),
            "additional_hint": sum(row.additional_hint is True for row in episodes),
            "imitation_only": sum(row.imitation_only is True for row in episodes),
            "manual_advance": sum(row.manual_advance is True for row in episodes),
            "caregiver_help": sum(
                row.caregiver_support == "helped" for row in episodes
            ),
        },
        "interruptions": {
            "count": len(interruptions),
            "recovered": sum(
                row.recovered_seconds is not None for row in interruptions
            ),
            "recovery_p90_seconds": percentile(
                [
                    row.recovered_seconds
                    for row in interruptions
                    if row.recovered_seconds is not None
                ],
                90,
            ),
            "unsafe_audio_or_scoring": sum(
                row.audio_or_scoring_while_disconnected is True for row in interruptions
            ),
            "audio_suppression_unknown": sum(
                row.audio_or_scoring_while_disconnected is None for row in interruptions
            ),
            "checkpoint_mismatches": sum(
                row.exact_checkpoint_restored is False for row in interruptions
            ),
            "checkpoint_unknown": sum(
                row.exact_checkpoint_restored is None for row in interruptions
            ),
        },
        "exit_integrity": {
            "live_tracks": sum(row.owned_tracks_after_exit or 0 for row in sessions),
            "track_audits_unknown": sum(
                row.owned_tracks_after_exit is None for row in sessions
            ),
            "late_playback": sum(
                row.late_playback_after_exit is True for row in sessions
            ),
            "playback_audits_unknown": sum(
                row.late_playback_after_exit is None for row in sessions
            ),
        },
        "summary_matches_records": audited_bool("summary_matches_records"),
        "outside_learning_in_sync": audited_bool("outside_learning_in_sync"),
    }


def paired_recovery(
    sessions: list[SessionObservation], seconds: float
) -> dict[str, Any]:
    pairs: dict[tuple[str, str], dict[str, bool]] = defaultdict(dict)
    for session in sessions:
        for episode in session.help_episodes:
            if episode.match_id:
                pairs[(session.family_id, episode.match_id)][session.variant] = (
                    recovered(episode, seconds)
                )
    families: dict[str, list[float]] = defaultdict(list)
    matched = 0
    for (family, _), pair in pairs.items():
        if "baseline" in pair and "candidate" in pair:
            families[family].append(
                100.0 * (int(pair["candidate"]) - int(pair["baseline"]))
            )
            matched += 1
    differences = [fmean(values) for values in families.values()]
    return {
        "matched_episode_pairs": matched,
        "unmatched_episode_blocks": len(pairs) - matched,
        "families_with_pairs": len(families),
        "family_weighted_change_percentage_points": fmean(differences)
        if differences
        else None,
        "descriptive_family_bootstrap_95_interval": bootstrap_interval(differences)
        if len(differences) >= 2
        else None,
        "interpretation": "Matched first-attempt observation only; equal family weights, not a randomized efficacy estimate.",
    }


def _artifact_hash(root: Path, name: str) -> str:
    if Path(name).is_absolute():
        raise ValueError("Evidence artifacts must be relative to the evidence root")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Evidence artifact must be a file inside the evidence root")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def analyze(batch: ObservationBatch, evidence_root: Path) -> dict[str, Any]:
    specification, fingerprint = contract()
    if batch.contract_sha256 != fingerprint:
        raise ValueError(
            "Observation contract changed; do not mix or silently rescore a frozen cohort"
        )
    required = {
        (case["id"], kind)
        for case in specification["cases"]
        for kind in case["evidence"]
    }
    recorded = {
        (row.case_id, row.evidence_class): row for row in batch.controlled_cases
    }
    if set(recorded) - required:
        raise ValueError("Unknown case or evidence class in the controlled matrix")
    matrix = []
    for case_id, kind in sorted(required):
        row = recorded.get((case_id, kind))
        matrix.append(
            {
                "case_id": case_id,
                "evidence_class": kind,
                "status": row.status if row else "not_run",
                "artifact": row.artifact if row else None,
                "artifact_sha256": _artifact_hash(evidence_root, row.artifact)
                if row and row.artifact
                else None,
            }
        )
    statuses = Counter(row["status"] for row in matrix)
    arms = {
        arm: arm_metrics(
            [row for row in batch.sessions if row.variant == arm],
            specification["targets"],
        )
        for arm in ("baseline", "candidate")
    }
    matched = paired_recovery(
        batch.sessions, specification["targets"]["recovery_window_seconds"]
    )
    candidate = arms["candidate"]
    problems = []
    for metric in ("live_tracks", "late_playback"):
        if candidate["exit_integrity"][metric]:
            problems.append(f"exit_integrity.{metric}")
    for metric in ("unsafe_audio_or_scoring", "checkpoint_mismatches"):
        if candidate["interruptions"][metric]:
            problems.append(f"interruptions.{metric}")
    for metric in ("summary_matches_records", "outside_learning_in_sync"):
        if candidate[metric]["numerator"] < candidate[metric]["denominator"]:
            problems.append(metric)
    p90 = candidate["starts"]["returning_p90_seconds"]
    if (
        p90 is not None
        and p90 > specification["targets"]["returning_start_p90_seconds"]
    ):
        problems.append("returning_start_p90_seconds")
    if statuses["failed"]:
        problems.append("controlled_case_failure")
    gain = matched["family_weighted_change_percentage_points"]
    complete_matrix = statuses["passed"] == len(required)
    measured_family_pairs = (
        matched["families_with_pairs"]
        if batch.evidence_kind == "family_observation"
        else 0
    )
    kpis = {
        "controlled_evidence": {
            "actual": statuses["passed"],
            "required": len(required),
            "status": "met"
            if complete_matrix
            else "missed"
            if statuses["failed"]
            else "pending",
        },
        "returning_start_p90_seconds": {
            "actual": p90,
            "target": specification["targets"]["returning_start_p90_seconds"],
            "status": "pending"
            if p90 is None
            else "met"
            if p90 <= specification["targets"]["returning_start_p90_seconds"]
            else "missed",
        },
        "paired_recovery_gain_percentage_points": {
            "actual": gain,
            "target": specification["targets"][
                "paired_recovery_gain_percentage_points"
            ],
            "status": "pending"
            if gain is None
            else "met"
            if gain
            >= specification["targets"]["paired_recovery_gain_percentage_points"]
            else "missed",
        },
        "formative_family_pairs": {
            "actual": measured_family_pairs,
            "minimum": specification["targets"]["formative_family_pairs_minimum"],
            "status": "met"
            if measured_family_pairs
            >= specification["targets"]["formative_family_pairs_minimum"]
            else "pending",
        },
    }
    observed_audits = (
        candidate["sessions"] > 0
        and not candidate["exit_integrity"]["track_audits_unknown"]
        and not candidate["exit_integrity"]["playback_audits_unknown"]
        and candidate["summary_matches_records"]["denominator"] > 0
        and candidate["outside_learning_in_sync"]["denominator"] > 0
        and not candidate["starts"]["status"].get("unknown", 0)
        and not candidate["recovery"]["unknown_evidence"]
    )
    keep = (
        not problems
        and observed_audits
        and all(value["status"] == "met" for value in kpis.values())
    )
    return {
        "version": batch.version,
        "contract_sha256": fingerprint,
        "observations_sha256": hashlib.sha256(
            batch.model_dump_json().encode("utf-8")
        ).hexdigest(),
        "cohort_id": batch.cohort_id,
        "evidence_kind": batch.evidence_kind,
        "scope": "Measurement report only; does not complete the implementation plan or authorize a rollout.",
        "decision": "fix_observed_failures"
        if problems
        else "keep_candidate_for_next_observation"
        if keep
        else "defer_conclusions_pending_complete_evidence",
        "observed_failures": problems,
        "kpis": kpis,
        "targets": specification["targets"],
        "controlled_matrix": {
            **rate(statuses["passed"], len(required)),
            "status_counts": dict(statuses),
            "complete": complete_matrix,
            "cases": matrix,
        },
        "arms": arms,
        "paired_recovery": matched,
        "limitations": [
            "Synthetic, adult and family batches are never pooled.",
            "Non-starters, unmatched pairs and unknown observations remain visible.",
            "No matched historical family baseline or delayed-learning evidence is inferred from system tests.",
            "The formative 8–12 family target is not a power calculation or an efficacy-trial sample size.",
        ],
    }


def practice_snapshot(
    conn: sqlite3.Connection, user_ids: list[int], now: datetime
) -> dict[str, Any]:
    """Aggregate all due review opportunities, including those with no created round."""
    if (
        not user_ids
        or len(set(user_ids)) != len(user_ids)
        or any(type(user) is not int or user <= 0 for user in user_ids)
    ):
        raise ValueError("Select a nonempty, unique set of positive cohort user IDs")
    if now.tzinfo is None:
        raise ValueError("Snapshot time must be timezone-aware")
    totals: Counter[str] = Counter(
        {
            key: 0
            for key in (
                "opened_attempts",
                "not_started_attempts",
                "started_attempts",
                "completed_attempts",
            )
        }
    )
    outcomes: Counter[str] = Counter()
    stages: dict[str, dict[str, Any]] = {
        stage: {
            "counts": Counter(
                {
                    key: 0
                    for key in (
                        "scheduled_words",
                        "not_due",
                        "due_words",
                        "round_not_created",
                        "round_created_not_started",
                        "missed_window_no_start",
                        "pending_within_window",
                        "started",
                        "completed",
                        "qualified_independent",
                        "in_window_observed",
                    )
                }
            ),
            "exclusions": Counter(),
            "outcomes": Counter(),
        }
        for stage in REVIEW_WINDOWS
    }
    for user_id in user_ids:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise ValueError("A selected cohort user does not exist in this database")
        attempts = conn.execute(
            "SELECT * FROM reading_attempts WHERE user_id=?", (user_id,)
        ).fetchall()
        totals["opened_attempts"] += len(attempts)
        totals["not_started_attempts"] += sum(
            row["started_at"] is None for row in attempts
        )
        totals["started_attempts"] += sum(
            row["started_at"] is not None for row in attempts
        )
        totals["completed_attempts"] += sum(
            row["completed_at"] is not None for row in attempts
        )
        outcomes.update(
            {
                row["kind"]: row["count"]
                for row in conn.execute(
                    """SELECT o.kind,COUNT(*) AS count FROM reading_outcomes o JOIN reading_attempts a
            ON a.id=o.attempt_id WHERE a.user_id=? GROUP BY o.kind""",
                    (user_id,),
                )
            }
        )
        anchors = conn.execute(
            """SELECT w.word,MIN(a.completed_at) AS anchor FROM reading_practice_words w
            JOIN reading_practice_rounds r ON r.id=w.round_id
            JOIN reading_attempts a ON a.user_id=r.user_id AND a.story_id=CAST(r.story_id AS TEXT)
            WHERE w.user_id=? AND w.stage='retry' GROUP BY w.word HAVING anchor IS NOT NULL""",
            (user_id,),
        ).fetchall()
        for source in anchors:
            elapsed = (
                now - datetime.fromisoformat(source["anchor"])
            ).total_seconds() / 3600
            for stage, (lower, upper) in REVIEW_WINDOWS.items():
                bucket = stages[stage]
                counts = bucket["counts"]
                counts["scheduled_words"] += 1
                if elapsed < lower:
                    counts["not_due"] += 1
                    continue
                counts["due_words"] += 1
                row = conn.execute(
                    """SELECT r.story_id FROM reading_practice_words w JOIN reading_practice_rounds r ON r.id=w.round_id
                    WHERE w.user_id=? AND w.word=? AND w.stage=?""",
                    (user_id, source["word"], stage),
                ).fetchone()
                attempt = (
                    first_started_attempt(conn, user_id, row["story_id"])
                    if row
                    else None
                )
                if row is None:
                    counts["round_not_created"] += 1
                elif attempt is None:
                    counts["round_created_not_started"] += 1
                if attempt is None:
                    counts[
                        "missed_window_no_start"
                        if elapsed >= upper
                        else "pending_within_window"
                    ] += 1
                evidence = word_evidence(
                    conn,
                    user_id=user_id,
                    word=source["word"],
                    stage=stage,
                    attempt=attempt,
                )
                counts["started"] += attempt is not None
                counts["completed"] += evidence["complete"]
                counts["qualified_independent"] += evidence["qualified"]
                counts["in_window_observed"] += evidence["in_window"] is True
                bucket["exclusions"].update(evidence["exclusions"])
                bucket["outcomes"].update(evidence["outcomes"])
    return {
        "version": EVIDENCE_VERSION,
        "snapshot_at": now.isoformat(),
        "cohort_users": len(user_ids),
        "attempts": dict(totals),
        "raw_outcomes": dict(outcomes),
        "reviews": {
            stage: {
                "window_hours": list(REVIEW_WINDOWS[stage]),
                "counts": dict(bucket["counts"]),
                "exclusions": dict(bucket["exclusions"]),
                "raw_target_outcomes": dict(bucket["outcomes"]),
                "confirmed_independent_per_due_word": rate(
                    bucket["counts"]["qualified_independent"],
                    bucket["counts"]["due_words"],
                ),
            }
            for stage, bucket in stages.items()
        },
        "limitations": [
            "Opened attempts are not all offered starts: a permission failure before connection needs an observer record.",
            "Due-word denominator includes missing follow-ups and unoffered later stages after an incomplete prerequisite.",
            "Exclusion counts overlap. Missing evidence is not a failed reading or a reason to remove school knowledge.",
            "App observation plus parent report is not independently validated retention or reading ability.",
            "Snapshot includes the current recorded cohort state, not a historical reconstruction.",
        ],
    }


def read_practice_snapshot(path: Path, user_ids: list[int]) -> dict[str, Any]:
    resolved = path.resolve(strict=True)
    with closing(sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        return practice_snapshot(conn, user_ids, datetime.now(timezone.utc))


def template(kind: str, cohort: str) -> dict[str, Any]:
    specification, fingerprint = contract()
    return ObservationBatch.model_validate(
        {
            "version": specification["version"],
            "contract_sha256": fingerprint,
            "cohort_id": cohort,
            "evidence_kind": kind,
            "sessions": [],
            "controlled_cases": [
                {
                    "case_id": case["id"],
                    "evidence_class": evidence,
                    "status": "not_run",
                    "artifact": None,
                }
                for case in specification["cases"]
                for evidence in case["evidence"]
            ],
        }
    ).model_dump()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    blank = commands.add_parser(
        "template", help="Create a pending observation packet; no results are invented"
    )
    blank.add_argument(
        "--evidence-kind",
        required=True,
        choices=["synthetic", "adult_simulation", "family_observation"],
    )
    blank.add_argument("--cohort-id", required=True)
    review = commands.add_parser(
        "analyze", help="Check the frozen contract and analyze observer records"
    )
    review.add_argument("--observations", type=Path, required=True)
    review.add_argument("--evidence-root", type=Path, required=True)
    snapshot = commands.add_parser(
        "practice",
        help="Read only the explicitly selected cohort; no names, words or audio are exported",
    )
    snapshot.add_argument("--database", type=Path, required=True)
    snapshot.add_argument("--user-id", type=int, action="append", required=True)
    snapshot.add_argument(
        "--evidence-kind",
        required=True,
        choices=["synthetic", "adult_simulation", "family_observation"],
    )
    snapshot.add_argument("--cohort-id", required=True)
    for command in (blank, review, snapshot):
        command.add_argument(
            "--output", type=Path, help="Exclusive-create JSON output; omit to print"
        )
    args = parser.parse_args()
    try:
        if args.command == "template":
            result = template(args.evidence_kind, args.cohort_id)
        elif args.command == "analyze":
            batch = ObservationBatch.model_validate_json(
                args.observations.read_text(encoding="utf-8")
            )
            result = analyze(batch, args.evidence_root)
        else:
            # Reuse validation of cohort identity/evidence class without attaching observer results.
            identity = template(args.evidence_kind, args.cohort_id)
            result = {
                **read_practice_snapshot(args.database, args.user_id),
                "cohort_id": identity["cohort_id"],
                "evidence_kind": identity["evidence_kind"],
            }
        payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(payload)
        else:
            print(payload, end="")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

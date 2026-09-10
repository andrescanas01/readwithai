"""Create randomized, model-blinded human-review packets with a separate key."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
from pathlib import Path
from typing import Any, Literal

from .schemas import (
    RealtimeEpisodeResult,
    RegularDecisionResult,
    ReviewAssignment,
    ReviewKey,
    load_jsonl,
)


def _blind_id(source_id: str, seed: int) -> str:
    digest = hashlib.sha256(f"{seed}:{source_id}".encode()).hexdigest()[:16]
    return f"blind-{digest}"


def build_review_packet(
    records: list[RegularDecisionResult] | list[RealtimeEpisodeResult],
    *,
    kind: Literal["regular", "realtime"],
    per_arm: int,
    double_score_fraction: float,
    seed: int,
) -> tuple[list[ReviewAssignment], list[ReviewKey]]:
    if per_arm < 1:
        raise ValueError("per_arm must be positive")
    if not 0.2 <= double_score_fraction <= 1:
        raise ValueError("double_score_fraction must be at least the required 20%")
    by_arm: dict[str, list[Any]] = {}
    for record in records:
        by_arm.setdefault(record.arm, []).append(record)
    if not by_arm:
        raise ValueError("review results cannot be empty")
    rng = random.Random(seed)
    by_arm_cell: dict[str, dict[tuple[str, int], Any]] = {}
    for arm, arm_records in by_arm.items():
        cells: dict[tuple[str, int], Any] = {}
        for record in arm_records:
            cell = (record.scenario_id, getattr(record, "replicate", 1))
            if cell in cells:
                raise ValueError(f"review results duplicate an arm/cell: {arm}:{cell}")
            cells[cell] = record
        by_arm_cell[arm] = cells
    scenario_ids_by_arm = {
        arm: {scenario_id for scenario_id, _replicate in cells}
        for arm, cells in by_arm_cell.items()
    }
    common_scenario_ids = set.intersection(*scenario_ids_by_arm.values())
    common_replicates_by_scenario = {
        scenario_id: set.intersection(
            *(
                {
                    replicate
                    for candidate_id, replicate in cells
                    if candidate_id == scenario_id
                }
                for cells in by_arm_cell.values()
            )
        )
        for scenario_id in common_scenario_ids
    }
    common_scenario_ids = {
        scenario_id
        for scenario_id, replicates in common_replicates_by_scenario.items()
        if replicates
    }
    if len(common_scenario_ids) < per_arm:
        raise ValueError(
            f"only {len(common_scenario_ids)} matched scenario/replicate cells are "
            f"available to every arm; {per_arm} are required"
        )
    matched_scenario_ids = sorted(common_scenario_ids)
    rng.shuffle(matched_scenario_ids)
    matched_scenario_ids = matched_scenario_ids[:per_arm]

    matched_replicate = {
        scenario_id: rng.choice(
            sorted(common_replicates_by_scenario[scenario_id])
        )
        for scenario_id in matched_scenario_ids
    }
    selected: list[Any] = []
    double_record_ids: set[int] = set()
    for arm in sorted(by_arm):
        arm_selected = [
            by_arm_cell[arm][(scenario_id, matched_replicate[scenario_id])]
            for scenario_id in matched_scenario_ids
        ]
        selected.extend(arm_selected)
        arm_double_count = math.ceil(len(arm_selected) * double_score_fraction)
        double_record_ids.update(
            id(record) for record in rng.sample(arm_selected, k=arm_double_count)
        )
    rng.shuffle(selected)

    assignments: list[ReviewAssignment] = []
    keys: list[ReviewKey] = []
    seen_blind_ids: set[str] = set()
    for record in selected:
        source_record_id = (
            f"{record.run_id}:{record.scenario_id}:{record.arm}:"
            f"{getattr(record, 'replicate', 1)}"
        )
        blind_id = _blind_id(source_record_id, seed)
        if blind_id in seen_blind_ids:
            raise ValueError("review source records must be unique")
        seen_blind_ids.add(blind_id)
        if kind == "regular":
            decision = record.decision
            response_text = decision.say if decision else ""
            tool_name = decision.tool.value if decision and decision.tool else ""
            tool_arguments = dict(decision.tool_args) if decision else {}
            tool_sequence = (
                [{"name": tool_name, "arguments": tool_arguments}] if tool_name else []
            )
        else:
            response_text = ""
            tool_sequence = [dict(item) for item in record.review_tool_calls]
            first_tool = tool_sequence[0] if tool_sequence else {}
            tool_name = str(first_tool.get("name", ""))
            arguments = first_tool.get("arguments", {})
            tool_arguments = dict(arguments) if isinstance(arguments, dict) else {}
        base = {
            "blind_id": blind_id,
            # Do not expose source naming conventions; the hidden key owns source mapping.
            "scenario_id": blind_id,
            "artifact_reference": f"review://{blind_id}",
            "review_context": record.review_context,
            "response_text": response_text,
            "tool_name": tool_name,
            "tool_arguments": tool_arguments,
            "tool_sequence": tool_sequence,
        }
        assignments.append(ReviewAssignment(reviewer_slot="primary", **base))
        if id(record) in double_record_ids:
            assignments.append(ReviewAssignment(reviewer_slot="secondary", **base))
        keys.append(
            ReviewKey(
                blind_id=blind_id,
                source_record_id=source_record_id,
                arm=record.arm,
                model=record.model,
                artifact_reference=record.artifact_reference,
            )
        )
    return assignments, keys


def _materialize_realtime_artifacts(
    assignments: list[ReviewAssignment],
    keys: list[ReviewKey],
    *,
    artifact_root: Path,
    output_dir: Path,
) -> list[ReviewAssignment]:
    """Copy tutor-only WAVs under blind IDs without exposing the hidden arm path."""

    root = artifact_root.resolve()
    output = output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    blinded_paths: dict[str, str] = {}
    for key in keys:
        relative = Path(key.artifact_reference)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(
                "Realtime artifact references must be relative to --artifact-root"
            )
        source = (root / relative).resolve()
        if not source.is_relative_to(root) or source.suffix.casefold() != ".wav":
            raise ValueError("Realtime review artifact escaped its root or is not WAV")
        destination = output / f"{key.blind_id}.wav"
        with (
            source.open("rb") as source_handle,
            destination.open("xb") as destination_handle,
        ):
            shutil.copyfileobj(source_handle, destination_handle)
        blinded_paths[key.blind_id] = str(destination)
    return [
        assignment.model_copy(
            update={"artifact_reference": blinded_paths[assignment.blind_id]}
        )
        for assignment in assignments
    ]


def _write_jsonl_exclusive(path: Path, records: list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        for record in records:
            handle.write(record.model_dump_json(exclude_none=True) + "\n")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=["regular", "realtime"], required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--packet-output", type=Path, required=True)
    parser.add_argument("--key-output", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--artifact-output-dir", type=Path)
    parser.add_argument("--per-arm", type=int, default=75)
    parser.add_argument("--double-score-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=20260731)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.packet_output.resolve() == args.key_output.resolve():
        raise SystemExit("packet and hidden key must use different output paths")
    if args.packet_output.exists() or args.key_output.exists():
        raise SystemExit("refusing to overwrite an existing review packet or key")
    if args.kind == "regular":
        records = load_jsonl(args.results, RegularDecisionResult)
    else:
        if args.artifact_root is None or args.artifact_output_dir is None:
            raise SystemExit(
                "Realtime review requires --artifact-root and --artifact-output-dir"
            )
        records = load_jsonl(args.results, RealtimeEpisodeResult)
    assignments, keys = build_review_packet(
        records,
        kind=args.kind,
        per_arm=args.per_arm,
        double_score_fraction=args.double_score_fraction,
        seed=args.seed,
    )
    if args.kind == "realtime":
        assignments = _materialize_realtime_artifacts(
            assignments,
            keys,
            artifact_root=args.artifact_root,
            output_dir=args.artifact_output_dir,
        )
    _write_jsonl_exclusive(args.packet_output, assignments)
    _write_jsonl_exclusive(args.key_output, keys)
    print(
        json.dumps(
            {
                "unique_items": len(keys),
                "assignments": len(assignments),
                "packet": str(args.packet_output.resolve()),
                "key": str(args.key_output.resolve()),
                "warning": "Keep the key hidden from reviewers until scoring is locked.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

"""Local full-session lifecycle coverage for the candidate Regular policy."""

from __future__ import annotations

import pytest

from evals.run_regular_policy_soak import run_regular_policy_soak


@pytest.mark.asyncio
async def test_repeated_local_soak_proves_delivery_recovery_and_cleanup() -> None:
    report = await run_regular_policy_soak(iterations=2)

    assert report.sessions_executed == 8
    assert report.external_requests == 0
    assert report.tutor_actions_delivered == 4
    assert report.local_recovery_outcomes == 4
    assert report.echo_audio_chunks_suppressed == 2
    assert report.provider_failures_recovered_safely == 2
    assert report.recording_stop_cancellations == 2
    assert report.disconnects_during_tts == 2
    assert report.response_windows_closed_after_recovery == 2
    assert report.late_actions_after_close == 0
    assert report.orphan_tutor_tasks == 0
    assert report.stuck_playback_sessions == 0
    assert report.direct_first_action_tts_inclusive.p95_ms < 1_000
    assert report.provider_failure_first_action_tts_inclusive.p95_ms < 100
    assert report.all_checks_passed is True
    assert report.production_authorization is False

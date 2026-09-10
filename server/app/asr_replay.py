"""Optional ASR replay diagnostics for reading sessions.

The recorder writes newline-delimited JSON so a real session can be inspected or
replayed without scraping application logs. It is intentionally best-effort:
diagnostic failures must never affect the reading loop.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

logger = logging.getLogger(__name__)


class AsrReplayRecorder:
    """Write session audio and scoring decisions to a JSONL replay file."""

    def __init__(self, *, session_id: str, base_dir: str) -> None:
        self.session_id = session_id
        self._dir = Path(base_dir).expanduser()
        self._path = self._dir / f"{session_id}.jsonl"
        self._event_id = 0

        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            logger.info("ASR_REPLAY: recording enabled path=%s", self._path)
        except Exception:
            logger.error("ASR_REPLAY: failed to create directory %s", self._dir, exc_info=True)

    @property
    def path(self) -> Path:
        return self._path

    def record_audio_chunk(
        self,
        *,
        pcm_base64: str,
        word_index: int,
        expected_word: str,
        total_samples_received: int,
    ) -> None:
        sample_count = 0
        try:
            sample_count = len(base64.b64decode(pcm_base64)) // 2
        except Exception:
            pass

        self._write({
            "event": "audio_chunk",
            "word_index": word_index,
            "expected_word": expected_word,
            "total_samples_received": total_samples_received,
            "sample_count": sample_count,
            "sample_rate": 16000,
            "encoding": "pcm_s16le_base64",
            "pcm_base64": pcm_base64,
        })

    def record_asr_result(
        self,
        *,
        word_index: int,
        expected_word: str,
        transcript: str,
        words_data: Iterable[Tuple[str, int]],
        filtered_candidates: Iterable[Tuple[str, int]],
        committed_sample_position: int,
        processed_sample_position: int,
        total_samples_received: int,
        buffer_seconds: float,
    ) -> None:
        self._write({
            "event": "asr_result",
            "word_index": word_index,
            "expected_word": expected_word,
            "transcript": transcript,
            "words_data": _word_positions(words_data),
            "filtered_candidates": _word_positions(filtered_candidates),
            "committed_sample_position": committed_sample_position,
            "processed_sample_position": processed_sample_position,
            "total_samples_received": total_samples_received,
            "buffer_seconds": buffer_seconds,
        })

    def record_decision(
        self,
        *,
        word_index: int,
        expected_word: str,
        decision: str,
        attempts: int,
        threshold: Optional[float] = None,
        match_score: Optional[float] = None,
        spoken_word: Optional[str] = None,
        spoken_abs_sample: Optional[int] = None,
        reason: str = "",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        payload: Dict[str, Any] = {
            "event": "decision",
            "word_index": word_index,
            "expected_word": expected_word,
            "decision": decision,
            "attempts": attempts,
            "threshold": threshold,
            "match_score": match_score,
            "spoken_word": spoken_word,
            "spoken_abs_sample": spoken_abs_sample,
            "reason": reason,
        }
        if extra:
            payload["extra"] = extra
        self._write(payload)

    def _write(self, payload: Dict[str, Any]) -> None:
        try:
            self._event_id += 1
            payload = {
                "event_id": self._event_id,
                "session_id": self.session_id,
                "recorded_at": time.time(),
                **payload,
            }
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, separators=(",", ":"), default=str))
                fh.write("\n")
        except Exception:
            logger.debug("ASR_REPLAY: failed to write event", exc_info=True)


def _word_positions(words: Iterable[Tuple[str, int]]) -> list[dict[str, Any]]:
    return [{"word": word, "abs_sample": abs_sample} for word, abs_sample in words]


__all__ = ["AsrReplayRecorder"]

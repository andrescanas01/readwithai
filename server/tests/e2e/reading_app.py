"""Isolated TCP test app: production routes/SQLite, no acoustic or paid-model calls.

Run only as a module. Its temporary database and fixture endpoints never belong to
the normal application. Assertions report any unexpected attempt to invoke a model.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
import signal
import tempfile
from pathlib import Path
from typing import Any


def run(directory: str) -> None:
    os.environ["READWITHAI_DB_PATH"] = str(Path(directory) / "journey.db")
    from app import config

    settings = config.Settings(
        openai_api_key="fixture-only-key",
        enable_audio_enhancement=False,
        enable_realtime_tutoring=False,
        enable_asr_replay_recording=False,
    )
    config.get_settings = lambda: settings

    from app import scoring, tutor

    def record_call(kind: str) -> None:
        from app import database

        with database.get_db() as conn:
            conn.execute("INSERT INTO fixture_model_calls(kind) VALUES (?)", (kind,))

    original_scorer = scoring.ScoringService

    class ModelFreeScorer:
        decode_audio_chunk = original_scorer.decode_audio_chunk

        def transcribe_with_timestamps(self, waveform: Any) -> Any:
            record_call("asr")
            raise AssertionError(
                "This journey tests controls/persistence, not acoustic inference"
            )

    class ModelFreeTutor:
        def __init__(self, settings: config.Settings) -> None:
            pass

        async def decide(self, *args: Any, **kwargs: Any) -> Any:
            record_call("tutor")
            raise AssertionError(
                "No external-model call is allowed in the model-free journey"
            )

        async def aclose(self) -> None:
            pass

    scoring.ScoringService = ModelFreeScorer
    tutor.TutorAgent = ModelFreeTutor
    from app import media_storage

    media_storage.MEDIA_DIR = Path(directory)
    media_storage.ILLUSTRATIONS_DIR = Path(directory) / "illustrations"
    media_storage.ANIMATIONS_DIR = Path(directory) / "animations"
    from app import auth, database, main, models
    from app import story_generator

    async def no_story_model(*args: Any, **kwargs: Any) -> Any:
        record_call("story")
        raise AssertionError("Use starter stories in model-free browser journeys")

    async def no_media_model(*args: Any, **kwargs: Any) -> Any:
        record_call("media")
        raise AssertionError("Media generation is outside model-free journeys")

    story_generator.generate_story = no_story_model
    main.auto_generate_story_media = no_media_model
    from fastapi import Header, HTTPException
    import uvicorn

    app = main.create_app()
    with database.get_db() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS fixture_model_calls(kind TEXT NOT NULL)"
        )

    def learner(authorization: str) -> models.User:
        user = auth.get_current_user(authorization.removeprefix("Bearer "))
        if user is None:
            raise HTTPException(401)
        return user

    @app.post("/__fixture__/story")
    async def seed_story(authorization: str = Header()) -> dict[str, int]:
        user = learner(authorization)
        story = models.create_user_story(
            user.id, "A small reading", "Cat dog sun.", ["sun"]
        )
        return {"story_id": story.id}

    @app.post("/__fixture__/fail-save")
    async def fail_save(authorization: str = Header()) -> dict[str, bool]:
        user = learner(authorization)
        with database.get_db() as conn:
            conn.execute(f"""CREATE TRIGGER fail_save_{user.id} BEFORE UPDATE OF current_index ON reading_attempts
                WHEN OLD.user_id = {user.id}
                BEGIN SELECT RAISE(ABORT, 'journey injected disk failure'); END""")
        return {"enabled": True}

    @app.delete("/__fixture__/fail-save")
    async def recover_save(authorization: str = Header()) -> dict[str, bool]:
        user = learner(authorization)
        with database.get_db() as conn:
            conn.execute(f"DROP TRIGGER IF EXISTS fail_save_{user.id}")
        return {"enabled": False}

    @app.get("/__fixture__/model-calls")
    async def model_calls() -> dict[str, list[str]]:
        with database.get_db() as conn:
            return {
                "calls": [
                    row[0]
                    for row in conn.execute("SELECT kind FROM fixture_model_calls")
                ]
            }

    @app.get("/__fixture__/worker")
    async def worker() -> dict[str, int]:
        return {"pid": os.getpid()}

    @app.post("/__fixture__/restart")
    async def restart(authorization: str = Header()) -> dict[str, int]:
        learner(authorization)
        # Abruptly end only this isolated worker; its supervisor preserves the DB.
        asyncio.get_running_loop().call_later(0.15, os._exit, 75)
        return {"pid": os.getpid()}

    uvicorn.run(app, host="127.0.0.1", port=8001, log_level="warning")


def supervise() -> None:
    child = None
    stopping = False

    def stop(signum: int, frame: Any) -> None:
        nonlocal stopping
        stopping = True
        if child is not None and child.is_alive():
            child.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with tempfile.TemporaryDirectory(prefix="readwithai-journey-") as directory:
        try:
            while not stopping:
                child = multiprocessing.get_context("spawn").Process(
                    target=run, args=(directory,)
                )
                child.start()
                child.join()
                if child.exitcode != 75:
                    break
        finally:
            if child is not None and child.is_alive():
                child.terminate()
                child.join(timeout=5)
                if child.is_alive():
                    child.kill()
                    child.join()


if __name__ == "__main__":
    supervise()

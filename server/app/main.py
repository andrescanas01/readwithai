"""FastAPI application entrypoint for the reading tutor backend."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from typing import Dict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .progress import ProgressRepository
from .stories import STORIES, Story, get_story
from .transcription import OpenAIRealtimeClient, SessionState, extract_transcript
from .tutor import TutorAgent

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="ReadWithAI Realtime Reading Tutor", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    progress_repo = ProgressRepository(settings)
    tutor_agent = TutorAgent(settings)

    @app.get("/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok", "environment": settings.app_environment}

    @app.get("/stories")
    async def list_stories() -> Dict[str, Dict[str, str]]:
        return {
            story_id: {"id": story.id, "title": story.title, "level": story.level, "content": story.content}
            for story_id, story in STORIES.items()
        }

    @app.websocket("/ws/session")
    async def reading_session(websocket: WebSocket, story_id: str = "flopsy", user_id: str | None = None):
        await websocket.accept()
        story = get_story(story_id)
        session_state = SessionState(story_id=story.id, words=story.words)
        session_id = str(uuid.uuid4())
        logger.info("Session %s started for story %s", session_id, story_id)

        async with OpenAIRealtimeClient(settings) as realtime:
            listener_task = asyncio.create_task(_relay_transcripts(websocket, realtime, tutor_agent, session_state, story))

            try:
                while True:
                    message = await websocket.receive_json()
                    msg_type = message.get("type")
                    if msg_type == "audio_chunk":
                        await realtime.send_audio_chunk(message["data"])
                    elif msg_type == "audio_commit":
                        await realtime.commit_audio()
                    elif msg_type == "end_session":
                        break
            except WebSocketDisconnect:
                logger.info("Session %s disconnected", session_id)
            finally:
                listener_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await listener_task

        if user_id and progress_repo.enabled:
            await progress_repo.record_attempt(
                user_id=user_id,
                story_id=story.id,
                word_index=session_state.current_index,
                correct=True,
            )

    return app


async def _relay_transcripts(
    websocket: WebSocket,
    realtime: OpenAIRealtimeClient,
    tutor_agent: TutorAgent,
    session_state: SessionState,
    story: Story,
) -> None:
    async for event in realtime.listen():
        transcript = extract_transcript(event)
        if not transcript:
            continue
        word_result = session_state.register_attempt(transcript.strip())
        response_payload = {
            "type": "transcription",
            "word": word_result.word,
            "expected": word_result.expected,
            "correct": word_result.correct,
            "similarity": word_result.similarity,
            "currentIndex": session_state.current_index,
            "complete": session_state.complete,
        }
        await websocket.send_json(response_payload)

        if not word_result.correct:
            attempts = session_state.attempts[word_result.expected.lower()]
            tutor_response = await tutor_agent.decide(
                word=word_result.expected,
                correct=False,
                attempts=attempts,
                transcript=word_result.word,
                story_context=story.content,
            )
            await websocket.send_json({"type": "tutor", **tutor_response.payload, "helperType": tutor_response.type})
        elif session_state.complete:
            await websocket.send_json(
                {
                    "type": "tutor",
                    "helperType": "celebration",
                    "message": "You finished the story! High five!",
                }
            )


app = create_app()

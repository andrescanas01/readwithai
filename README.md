# ReadWithAI – Real-Time Reading Tutor MVP

ReadWithAI is an MVP for a playful, AI-assisted reading tutor that listens to a child reading aloud, highlights their place in the story, and provides gentle coaching in real time. The project is structured as a monorepo with a FastAPI backend and a Vite/React frontend.

## Features

- 📚 **Story streaming UI** with current word highlighting and celebratory visuals.
- 🎤 **Realtime audio capture** in the browser streaming 16 kHz PCM frames over WebSockets.
- 🧠 **OpenAI-powered transcription and coaching** that checks each word and offers friendly hints via function calling.
- 📈 **Progress persistence scaffolding** with Supabase for storing user/story stats.
- 🚀 **Deployment ready** with `.env` templates, Docker-friendly backend and modern frontend build tooling.

## Project Layout

```
readwithai/
├── client/        # Vite + React frontend
├── server/        # FastAPI backend with realtime transcription bridge
└── README.md
```

### Backend (`server/`)

- `app/main.py`: FastAPI app, WebSocket endpoint, realtime relay and tutor orchestration.
- `app/transcription.py`: OpenAI Realtime WebSocket client and word matching utilities.
- `app/tutor.py`: LLM coach that decides when to supply pronunciation, definitions, or phonics hints.
- `app/progress.py`: Supabase integration for tracking learner progress.
- `app/stories.py`: Story catalog used by the MVP.
- `.env.example`: Configuration template.
- `pyproject.toml`: Python dependencies (`fastapi`, `websockets`, `httpx`, `openai`, `supabase`).

### Frontend (`client/`)

- `src/hooks/useAudioStream.ts`: Captures microphone audio, downsamples to 16 kHz PCM, encodes to base64.
- `src/hooks/useRealtimeTutor.ts`: Manages the WebSocket session and stores transcription/tutor events.
- `src/components/ReadingSession.tsx`: Core reading experience UI.
- `src/styles/global.css`: Soft, kid-friendly visual design.
- `.env.example`: Client environment variables.

## Getting Started

### Prerequisites

- Node.js 20+
- Python 3.10+
- An OpenAI API key with access to realtime transcription models
- Optional: Supabase project credentials for persistence

### Backend Setup

```bash
cd server
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env  # fill in your keys
uvicorn app.main:app --reload
```

The WebSocket endpoint is available at `ws://localhost:8000/ws/session`. The REST API exposes `GET /health` and `GET /stories`.

### Frontend Setup

```bash
cd client
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173` in a browser with microphone access enabled. Click **Start reading** to stream audio to the backend. Tutor hints appear in the “Coach corner”.

## Extending the MVP

- Swap in a managed TTS provider for server-generated audio hints.
- Replace the placeholder story catalog with Supabase-hosted stories and teacher dashboards.
- Integrate Supabase Auth to track learner identities and tailor content levels.
- Add celebratory animations and badges for milestones.
- Explore advanced pronunciation scoring (GOP) for phoneme-level feedback.

## License

This project is provided as an educational MVP. Customize and extend it to craft your own magical reading coach!

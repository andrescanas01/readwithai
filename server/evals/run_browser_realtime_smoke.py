"""Run one explicitly acknowledged live Chromium-to-OpenAI WebRTC smoke."""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.config import get_settings


def create_isolated_smoke_app() -> FastAPI:
    """Load the FastAPI app only after binding SQLite to the smoke directory."""

    database_path = os.environ.get("READWITHAI_BROWSER_SMOKE_DB_PATH")
    if not database_path:
        raise RuntimeError("READWITHAI_BROWSER_SMOKE_DB_PATH is required")

    from app import database

    database.DATABASE_PATH = Path(database_path)
    database.DATABASE_DIR = database.DATABASE_PATH.parent

    from app.main import app

    return app


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return int(candidate.getsockname()[1])


def _wait_for_backend(url: str, process: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("local smoke backend exited before becoming healthy")
        try:
            response = httpx.get(f"{url}/health", timeout=0.5)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise RuntimeError("local smoke backend did not become healthy within 20 seconds")


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--acknowledge-external-api-cost",
        action="store_true",
        help="Required acknowledgment for the short external Realtime session.",
    )
    return parser.parse_args()


def main() -> int:
    args = _arguments()
    if not args.acknowledge_external_api_cost:
        raise SystemExit(
            "live browser smoke requires --acknowledge-external-api-cost"
        )
    settings = get_settings()
    if not settings.openai_api_key:
        raise SystemExit("OPENAI_API_KEY is not configured")
    if shutil.which("npm") is None:
        raise SystemExit("npm is required for the browser smoke")

    server_root = Path(__file__).resolve().parents[1]
    client_root = server_root.parent / "client"
    port = _available_port()
    backend_url = f"http://127.0.0.1:{port}"
    environment = os.environ.copy()
    environment.update(
        {
            "APP_ENV": "development",
            "ENABLE_REALTIME_TUTORING": "true",
            "REALTIME_CLIENT_SIDE": "true",
            "REALTIME_MODEL": "gpt-realtime-2.1",
            "REALTIME_FULL_ENABLED": "true",
            "REALTIME_MINI_ENABLED": "true",
            "REALTIME_ROLLOUT_STAGE": "full_100",
            "REALTIME_ROLLOUT_WEIGHT": "1",
            "REALTIME_EXPERIMENT_ENABLED": "false",
            "REALTIME_EXPERIMENT_STAGE": "disabled_validation",
            "REALTIME_EXPERIMENT_MINI_WEIGHT": "0",
            "VITE_API_URL": backend_url,
            "VITE_RUN_REALTIME_BROWSER_INTEGRATION": "1",
        }
    )

    with tempfile.TemporaryDirectory(prefix="readwithai-browser-smoke-") as temp_dir:
        environment["READWITHAI_BROWSER_SMOKE_DB_PATH"] = str(
            Path(temp_dir) / "browser-smoke.db"
        )
        log_path = Path(temp_dir) / "backend.log"
        with log_path.open("w", encoding="utf-8") as backend_log:
            backend = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "evals.run_browser_realtime_smoke:create_isolated_smoke_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=server_root,
                env=environment,
                stdout=backend_log,
                stderr=subprocess.STDOUT,
                text=True,
            )
            try:
                _wait_for_backend(backend_url, backend)
                completed = subprocess.run(
                    ["npm", "run", "test:realtime-browser"],
                    cwd=client_root,
                    env=environment,
                    check=False,
                )
                return completed.returncode
            finally:
                backend.terminate()
                try:
                    backend.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    backend.kill()
                    backend.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())

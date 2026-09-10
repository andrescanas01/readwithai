"""Application package for the ReadWithAI real-time reading tutor backend."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI

__all__ = ["create_app"]


def create_app() -> FastAPI:
    """Load the application factory lazily to keep library imports side-effect free."""

    from .main import create_app as app_factory

    return app_factory()

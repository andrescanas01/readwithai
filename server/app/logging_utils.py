"""Logging helpers that retain stack locations without logging sensitive messages."""

from __future__ import annotations

import logging
import traceback


def log_sanitized_exception(
    logger: logging.Logger,
    message: str,
    exc: BaseException,
    *,
    level: int = logging.ERROR,
) -> None:
    """Log an exception category and traceback frames, omitting ``str(exc)``.

    Provider errors can echo prompts, transcripts, identifiers, signed URLs, or request
    bodies. ``logger.exception`` would copy that text into normal logs. This helper keeps
    the actionable file/line/function stack while deliberately excluding the exception
    message and locals.
    """

    frames = traceback.extract_tb(exc.__traceback__)
    # ``traceback.format_list`` also includes source-code lines. A source line can itself
    # contain a literal provider payload in generated/test code, so retain only locations.
    formatted_frames = "\n".join(
        f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}'
        for frame in frames
    ) or "<traceback unavailable>"
    logger.log(
        level,
        "%s category=%s\nSanitized traceback (exception text omitted):\n%s",
        message,
        type(exc).__name__,
        formatted_frames,
    )


__all__ = ["log_sanitized_exception"]

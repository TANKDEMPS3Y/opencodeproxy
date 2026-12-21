"""Small file logger with sensible defaults and secret-free messages."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

LOGGER_NAME = "tankopencode"


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state"
    )
    return Path(base) / "tankopencode"


def log_path() -> Path:
    return state_dir() / "tankopencode.log"


def setup(verbose: bool = False) -> logging.Logger:
    """Configure the package logger and return it.

    Logging must never prevent the application from starting, so failures to
    create the log file fall back to a no-op handler.
    """
    logger = logging.getLogger(LOGGER_NAME)
    if getattr(logger, "_tank_configured", False):
        return logger
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    try:
        directory = state_dir()
        directory.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(str(directory), 0o700)
        except OSError:
            pass
        handler = RotatingFileHandler(
            str(log_path()), maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())

    if verbose:
        stream = logging.StreamHandler(sys.stderr)
        stream.setLevel(logging.DEBUG)
        stream.setFormatter(formatter)
        logger.addHandler(stream)

    logger._tank_configured = True  # type: ignore[attr-defined]
    return logger


def get() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def redact(value: Optional[str]) -> str:
    """Return a placeholder for a secret."""
    if not value:
        return "<empty>"
    return "<redacted:%d chars>" % len(value)

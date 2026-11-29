"""Logging for MLenz.

A desktop app has no console, so a failure that only reaches the status bar
disappears with the window. Everything is also written to one rotating file
per user, in the platform's usual log directory:

* Windows: ``%LOCALAPPDATA%\\MLenz\\logs\\mlenz.log``
* macOS:   ``~/Library/Logs/MLenz/mlenz.log``
* Linux:   ``$XDG_STATE_HOME/mlenz/mlenz.log``

Kept free of Qt so the core modules can log without a display.
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOGGER_NAME = "mlenz"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 3
_configured = False


def log_directory() -> Path:
    """Directory that holds the log file on this platform."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "MLenz" / "logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "MLenz"
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "mlenz"


def log_file() -> Path:
    """Full path of the log file."""
    return log_directory() / "mlenz.log"


def configure(level: int = logging.INFO) -> Path:
    """Attach the rotating file handler once and return the log path.

    Safe to call more than once; the second call is a no-op. A failure to
    create the directory must not stop the application from starting, so the
    handler is skipped and the path is still returned.
    """
    global _configured
    path = log_file()
    if _configured:
        return path

    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            path, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        )
        logger.addHandler(handler)
    except OSError:
        # Read-only home, roaming profile, sandbox: run without a log file
        # rather than refusing to open the viewer.
        pass
    _configured = True
    return path


def get_logger(name: str) -> logging.Logger:
    """Logger under the ``mlenz`` namespace."""
    return logging.getLogger(f"{_LOGGER_NAME}.{name}")

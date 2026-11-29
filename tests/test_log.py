"""Tests for the rotating file log.

The app has no console, so this file is the only place a failure survives
the window closing.
"""

from __future__ import annotations

import logging

import pytest

import mlenz.log as mlog


@pytest.fixture
def isolated_log(tmp_path, monkeypatch):
    """Point the log at a temporary directory and detach any handlers."""
    monkeypatch.setattr(mlog, "log_directory", lambda: tmp_path / "logs")
    monkeypatch.setattr(mlog, "_configured", False)

    logger = logging.getLogger(mlog._LOGGER_NAME)
    previous = list(logger.handlers)
    for handler in previous:
        logger.removeHandler(handler)

    yield tmp_path / "logs" / "mlenz.log"

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    for handler in previous:
        logger.addHandler(handler)


def test_configure_writes_messages_to_the_file(isolated_log):
    path = mlog.configure(level=logging.INFO)

    mlog.get_logger("test").info("hello from the test")

    assert path == isolated_log
    assert path.exists()
    assert "hello from the test" in path.read_text(encoding="utf-8")


def test_configure_is_idempotent(isolated_log):
    first = mlog.configure()
    second = mlog.configure()

    assert first == second
    assert len(logging.getLogger(mlog._LOGGER_NAME).handlers) == 1


def test_get_logger_stays_in_the_mlenz_namespace():
    assert mlog.get_logger("ui").name == "mlenz.ui"

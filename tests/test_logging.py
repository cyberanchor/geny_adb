"""Tests for the custom TRACE logging level and configure_logging."""

from __future__ import annotations

import logging
from pathlib import Path

from geny_adb.core.logging import (
    TRACE,
    configure_logging,
    get_logger,
    trace_log,
)


def test_trace_constant_is_below_debug() -> None:
    assert TRACE == 5
    assert TRACE < logging.DEBUG


def test_trace_level_name_registered() -> None:
    # logging.addLevelName(TRACE, "TRACE") is called at import time.
    assert logging.getLevelName(TRACE) == "TRACE"


def test_logger_has_trace_method() -> None:
    logger = get_logger("test.trace_method")
    assert hasattr(logger, "trace")


def test_configure_logging_default_is_info(tmp_path: Path) -> None:
    log = configure_logging()
    # Root logger always allows TRACE; only handlers filter.
    assert log.level == TRACE
    assert any(h.level == logging.INFO for h in log.handlers)


def test_configure_logging_verbose_sets_debug() -> None:
    log = configure_logging(verbose=True)
    assert any(h.level == logging.DEBUG for h in log.handlers)


def test_configure_logging_trace_sets_trace() -> None:
    log = configure_logging(trace=True)
    assert any(h.level == TRACE for h in log.handlers)


def test_configure_logging_quiet_sets_warning() -> None:
    log = configure_logging(quiet=True)
    assert any(h.level == logging.WARNING for h in log.handlers)


def test_log_file_handler_always_trace(tmp_path: Path) -> None:
    log_path = tmp_path / "subdir" / "run.log"
    configure_logging(log_file=log_path)
    assert log_path.parent.exists()
    file_handlers = [h for h in logging.getLogger("geny_adb").handlers
                     if isinstance(h, logging.FileHandler)]
    assert file_handlers, "expected at least one FileHandler"
    assert all(h.level == TRACE for h in file_handlers)


def test_trace_log_helper_emits(tmp_path: Path) -> None:
    log_path = tmp_path / "trace.log"
    configure_logging(trace=True, log_file=log_path)
    logger = get_logger("test.helper")
    trace_log(logger, "hello %s", "world")
    # Flush all handlers
    for h in logging.getLogger("geny_adb").handlers:
        h.flush()
    text = log_path.read_text(encoding="utf-8")
    assert "hello world" in text
    assert "TRACE" in text

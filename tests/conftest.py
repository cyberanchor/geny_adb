"""Shared pytest fixtures."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _isolate_logging() -> Iterator[None]:
    """Reset logging state between tests so handlers don't leak."""
    yield
    logger = logging.getLogger("geny_adb")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

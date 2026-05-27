"""Logging setup shared by every command.

We expose a single :func:`configure_logging` factory that wires
:class:`~rich.logging.RichHandler` for the console (coloured, structured)
and a plain :class:`~logging.FileHandler` for the audit log.

A small :func:`get_logger` helper lets sub-modules grab a child logger
without repeating the ``"geny_adb"`` namespace.

Custom levels
-------------
Python's :mod:`logging` only defines five default levels (``DEBUG``,
``INFO``, ``WARNING``, ``ERROR``, ``CRITICAL``). For deep instrumentation
we add a sixth — :data:`TRACE` (numeric value ``5``, below ``DEBUG``) —
so very chatty entry/exit / argument-dump messages can be enabled
without drowning every regular debug log. The level is also surfaced as
the ``logger.trace(...)`` convenience method.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from rich.console import Console
from rich.logging import RichHandler

_ROOT_LOGGER_NAME: Final[str] = "geny_adb"

#: Numeric value for the ``TRACE`` log level (5, below ``DEBUG`` = 10).
TRACE: Final[int] = 5

logging.addLevelName(TRACE, "TRACE")


def _trace(self: logging.Logger, message: str, *args: Any, **kwargs: Any) -> None:
    """Bound method used as ``logging.Logger.trace``."""
    if self.isEnabledFor(TRACE):
        self._log(TRACE, message, args, **kwargs)


# Attach .trace() to the standard Logger class so every logger we obtain
# (including children) gets it. We type-ignore because mypy doesn't know
# about the dynamic attribute; callers should still use TRACE numerically
# in strict-typed code paths.
logging.Logger.trace = _trace  # type: ignore[attr-defined]


_CONSOLE: Final[Console] = Console(stderr=True, force_terminal=None)


def configure_logging(
    *,
    verbose: bool = False,
    quiet: bool = False,
    trace: bool = False,
    log_file: Path | None = None,
) -> logging.Logger:
    """Configure (or re-configure) the ``geny_adb`` logger tree.

    Args:
        verbose: If ``True`` the console handler is bumped to ``DEBUG``.
        quiet: If ``True`` the console handler is raised to ``WARNING``.
        trace: If ``True`` the console handler is lowered all the way to
            :data:`TRACE`. Implies ``verbose``.
        log_file: Optional path to a file that receives the full
            ``TRACE`` stream (rotation/cleanup is the caller's concern).

    Returns:
        The configured root logger for the package.

    The precedence between mutually-exclusive level flags is
    ``trace > verbose > quiet > INFO (default)``.
    """
    logger = logging.getLogger(_ROOT_LOGGER_NAME)
    logger.setLevel(TRACE)

    # Reset previous handlers so repeated configure calls are idempotent
    # (important for tests and when the CLI re-invokes setup).
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    if trace:
        console_level = TRACE
    elif verbose:
        console_level = logging.DEBUG
    elif quiet:
        console_level = logging.WARNING
    else:
        console_level = logging.INFO

    rich_handler = RichHandler(
        console=_CONSOLE,
        level=console_level,
        show_time=True,
        show_level=True,
        show_path=False,
        rich_tracebacks=True,
        markup=False,
    )
    rich_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(rich_handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(TRACE)
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)-7s] %(name)s: %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(file_handler)

    logger.propagate = False
    logger.debug(
        "logging configured: console=%s, file=%s",
        logging.getLevelName(console_level),
        str(log_file) if log_file else "<none>",
    )
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a child logger under the ``geny_adb`` namespace.

    Args:
        name: Optional dotted suffix (e.g. ``"commands.info"``). When
            ``None`` the package root logger is returned.
    """
    if name is None or name == _ROOT_LOGGER_NAME:
        return logging.getLogger(_ROOT_LOGGER_NAME)
    if name.startswith(_ROOT_LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")


# Re-export for users who want a typed accessor to the trace function
# without monkey-patching their own loggers.
def trace_log(logger: logging.Logger, message: str, *args: Any) -> None:
    """Emit *message* at :data:`TRACE` level on *logger*."""
    if logger.isEnabledFor(TRACE):
        logger._log(TRACE, message, args)


__all__ = [
    "TRACE",
    "configure_logging",
    "get_logger",
    "trace_log",
]


# Keep mypy happy when users do `logger.trace(...)`.
class _TraceLogger(logging.Logger):  # pragma: no cover - typing aid only
    """Augmented Logger protocol that advertises the ``.trace`` method."""

    trace: Callable[..., None]

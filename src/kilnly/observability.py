"""Operational logging for the CLI.

Kilnly is a local single-user tool, so there is no telemetry service
to phone home to; what an operator needs is a structured, greppable
record of what ran, who ran it, and what failed, on stderr (never
stdout, which carries command output and --json) and optionally in
a log file.

Configuration, highest precedence first:

- ``--verbose`` on the command line: INFO level.
- ``KILNLY_LOG_LEVEL``: DEBUG, INFO, WARNING, ERROR or CRITICAL.
- Default: WARNING, so failures are visible and successes are quiet.

``KILNLY_LOG_FILE`` additionally appends the same records to a file,
created 0600 like the database because log lines carry actor names
and entity codes. Every module logs through ``logging.getLogger``
under the ``kilnly`` namespace; this module owns the one handler
setup so embedding code (tests, other tools) keeps control of its
own logging until it calls :func:`configure_logging`.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from .errors import ValidationError

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_FORMAT = "%(asctime)s %(name)s %(levelname)s %(message)s"
_HANDLER_TAG = "kilnly-managed"


def resolve_level(verbose: bool = False, env: Mapping[str, str] | None = None) -> int:
    """The effective log level: --verbose beats the environment."""
    if verbose:
        return logging.INFO
    raw = (env if env is not None else os.environ).get("KILNLY_LOG_LEVEL", "")
    if not raw.strip():
        return logging.WARNING
    name = raw.strip().upper()
    if name not in LEVELS:
        raise ValidationError(
            f"KILNLY_LOG_LEVEL must be one of {', '.join(LEVELS)}: {raw!r}"
        )
    return int(getattr(logging, name))


def configure_logging(
    verbose: bool = False, env: Mapping[str, str] | None = None
) -> logging.Logger:
    """Install Kilnly's stderr (and optional file) handlers, once.

    Re-calling replaces the handlers this module installed rather
    than stacking duplicates, so repeated CLI invocations in one
    process (tests, embeddings) never double-log.
    """
    environ = env if env is not None else os.environ
    level = resolve_level(verbose, environ)
    logger = logging.getLogger("kilnly")
    for handler in list(logger.handlers):
        if getattr(handler, "_kilnly_tag", "") == _HANDLER_TAG:
            logger.removeHandler(handler)
            handler.close()
    formatter = logging.Formatter(_FORMAT)
    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setFormatter(formatter)
    stderr_handler._kilnly_tag = _HANDLER_TAG  # type: ignore[attr-defined]
    logger.addHandler(stderr_handler)
    log_file = environ.get("KILNLY_LOG_FILE", "").strip()
    if log_file:
        path = Path(log_file)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler._kilnly_tag = _HANDLER_TAG  # type: ignore[attr-defined]
        logger.addHandler(file_handler)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass  # a pre-existing file with its own mode is the operator's call
    logger.setLevel(level)
    logger.propagate = False
    return logger

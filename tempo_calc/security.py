"""CLI/logging helpers for secrets (MySQL password, etc.)."""

from __future__ import annotations

import getpass
import os
import warnings

MYSQL_PASSWORD_ENV = "TEMPO_MYSQL_PASSWORD"
SENSITIVE_LOG_KEYS = frozenset({"mysql_password", "password"})


def redact_for_log(payload: dict, *, sensitive_keys: frozenset[str] = SENSITIVE_LOG_KEYS) -> dict:
    """Return a shallow copy with sensitive string values replaced."""
    redacted = dict(payload)
    for key in sensitive_keys:
        if redacted.get(key):
            redacted[key] = "***"
    return redacted


def resolve_mysql_password(cli_password: str | None = None, *, warn_cli: bool = True) -> str:
    """Prefer env var, then optional CLI (deprecated), then interactive prompt."""
    env_val = os.environ.get(MYSQL_PASSWORD_ENV, "")
    if env_val:
        return env_val
    cli = (cli_password or "").strip()
    if cli:
        if warn_cli:
            warnings.warn(
                "--mysql-password exposes the password in process listings and shell history; "
                f"use {MYSQL_PASSWORD_ENV} or an interactive prompt instead.",
                stacklevel=3,
            )
        return cli
    try:
        return getpass.getpass("MySQL password: ")
    except (EOFError, KeyboardInterrupt):
        return ""

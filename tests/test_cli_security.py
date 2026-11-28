from __future__ import annotations

import pytest

from tempo_calc.security import MYSQL_PASSWORD_ENV, redact_for_log, resolve_mysql_password


def test_redact_for_log_masks_mysql_password():
    payload = {"mysql_host": "localhost", "mysql_password": "s3cret", "beam": 500}
    redacted = redact_for_log(payload)
    assert redacted["mysql_password"] == "***"
    assert redacted["mysql_host"] == "localhost"
    assert payload["mysql_password"] == "s3cret"


def test_redact_mysql_config_password_key():
    cfg = {"host": "h", "password": "pw", "user": "u"}
    assert redact_for_log(cfg)["password"] == "***"


def test_resolve_mysql_password_prefers_env(monkeypatch):
    monkeypatch.setenv(MYSQL_PASSWORD_ENV, "from-env")
    assert resolve_mysql_password("from-cli", warn_cli=False) == "from-env"


def test_resolve_mysql_password_warns_on_cli(monkeypatch):
    monkeypatch.delenv(MYSQL_PASSWORD_ENV, raising=False)
    with pytest.warns(UserWarning, match="--mysql-password"):
        assert resolve_mysql_password("cli-only", warn_cli=True) == "cli-only"

import json
import logging

from accelerator.config import PostgresSettings, Secret
from accelerator.logging_utils import JsonFormatter, redact_text


def test_secret_never_renders():
    s = Secret("hunter2")
    assert "hunter2" not in repr(s) and "hunter2" not in str(s) and s.reveal() == "hunter2"


def test_inline_secrets_are_redacted():
    out = redact_text("connect password=hunter2 token: abc123 and Bearer eyJhbGciOiJIUzI1NiJ9")
    assert "hunter2" not in out and "abc123" not in out and "eyJhbGci" not in out


def test_extra_fields_with_secret_names_are_redacted():
    rec = logging.makeLogRecord({"msg": "login", "password": "hunter2", "api_key": "k", "user": "ana"})
    payload = json.loads(JsonFormatter().format(rec))
    assert payload["password"] == payload["api_key"] == "***REDACTED***" and payload["user"] == "ana"


def test_connector_describe_has_no_secret():
    from accelerator.connectors.live import PostgresConnector
    c = PostgresConnector(PostgresSettings(host="h", database="d", user="u", password=Secret("hunter2")))
    assert "hunter2" not in json.dumps(c.describe())


def test_connection_errors_do_not_leak_password():
    from accelerator.connectors.base import ConnectorError
    from accelerator.connectors.live import PostgresConnector
    c = PostgresConnector(PostgresSettings(host="127.0.0.1", port=1, database="d", user="u",
                                           password=Secret("hunter2")))
    try:
        c.test_connection()
        status = c.test_connection()
        assert "hunter2" not in status.message
    except ConnectorError as exc:
        assert "hunter2" not in str(exc)

import io
import logging

import pytest
from fastapi import HTTPException

from infer import api, database
from infer.privacy.logging import install_log_redaction


def test_meta_webhook_verification_fails_closed_without_configured_token(monkeypatch):
    monkeypatch.setattr(api.settings, "whatsapp_verify_token", None)
    with pytest.raises(HTTPException) as error:
        api.verify_whatsapp_webhook("subscribe", None, "challenge")
    assert error.value.status_code == 403

    monkeypatch.setattr(api.settings, "whatsapp_verify_token", "secret-token")
    with pytest.raises(HTTPException):
        api.verify_whatsapp_webhook("subscribe", "wrong-token", "challenge")
    assert api.verify_whatsapp_webhook("subscribe", "secret-token", "challenge") == "challenge"


def test_log_redaction_filter_redacts_child_logger_via_parent_handler():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    parent = logging.getLogger("infer-redaction-test")
    parent.handlers = [handler]
    parent.propagate = False
    child = logging.getLogger("infer-redaction-test.child")
    child.propagate = True

    install_log_redaction(parent)
    child.warning("payer 9876543210 GSTIN 27AAAAA0000A1Z5")

    output = stream.getvalue()
    assert "9876543210" not in output
    assert "27AAAAA0000A1Z5" not in output


def test_save_chat_session_partial_update_does_not_reset_language(monkeypatch):
    class Cursor:
        def __init__(self):
            self.sql = ""
            self.params = None

        def execute(self, sql, params=None):
            self.sql = sql
            self.params = params

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()
            self.committed = False

        def cursor(self):
            return self.cursor_instance

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    connection = Connection()
    monkeypatch.setattr(database, "get_connection", lambda: connection)

    database.save_chat_session("simulator:1", {"active_run_id": "run-1"})

    assert connection.committed is True
    assert "COALESCE(%s, chat_sessions.language)" in connection.cursor_instance.sql
    assert "english" not in connection.cursor_instance.params
    assert connection.cursor_instance.params[5] is None
    assert connection.cursor_instance.params[-1] is None

import pytest
from fastapi import HTTPException

from infer import api
from infer.database import candidate_hash

CANDIDATE = {"invoice_number": "INV-1", "total_amount": "100.00"}


def _run(**overrides):
    record = {
        "run_id": "run-1",
        "status": "needs_approval",
        "candidate": CANDIDATE,
        "candidate_hash": candidate_hash(CANDIDATE),
        "rule_results": [],
        "sender_id": "919999999999",
    }
    record.update(overrides)
    return record


def test_candidate_hash_is_stable_and_sensitive():
    assert candidate_hash({"a": 1, "b": "x"}) == candidate_hash({"b": "x", "a": 1})
    assert candidate_hash({"a": 1}) != candidate_hash({"a": 2})


def test_held_invoice_requires_recorded_override(monkeypatch):
    held = _run(status="held")
    monkeypatch.setattr(api, "get_approval_run", lambda run_id: held)

    with pytest.raises(HTTPException) as blocked:
        api.approve_fake_invoice("run-1", override=True)

    assert blocked.value.status_code == 409
    assert "/runs/run-1/override" in blocked.value.detail


def test_stale_candidate_is_not_approved(monkeypatch):
    stale = _run(candidate_hash=candidate_hash({"invoice_number": "INV-OLD"}))
    monkeypatch.setattr(api, "get_approval_run", lambda run_id: stale)

    with pytest.raises(HTTPException) as blocked:
        api.approve_fake_invoice("run-1", override=False)

    assert blocked.value.status_code == 409
    assert "stale" in blocked.value.detail.lower()


def test_auto_export_on_approval(monkeypatch):
    state = {"status": "needs_approval"}

    def fake_get(run_id):
        return _run(status=state["status"])

    class Graph:
        def invoke(self, *args, **kwargs):
            state["status"] = "posted"
            return {"status": "posted"}

    monkeypatch.setattr(api, "get_approval_run", fake_get)
    monkeypatch.setattr(api.app.state, "invoice_graph", Graph(), raising=False)
    monkeypatch.setattr(api.settings, "tally_auto_export", True)
    called = {}

    def fake_export(run_id, export_format):
        called.update(run_id=run_id, export_format=export_format)
        return {"export_id": 7, "file_name": "ledgerflow_INV-1.xml"}

    monkeypatch.setattr(api, "create_tally", fake_export)

    result = api.approve_fake_invoice("run-1", override=False)

    assert result["auto_export"]["file_name"] == "ledgerflow_INV-1.xml"
    assert called == {"run_id": "run-1", "export_format": "xml"}

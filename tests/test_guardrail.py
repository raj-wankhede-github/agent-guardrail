from fastapi.testclient import TestClient

from app.guardrail import classify_risk, estimate_cost
from app.main import app
from app.models import RiskLevel

client = TestClient(app)


def test_low_risk_tool_classified_correctly():
    assert classify_risk("search_documents") == RiskLevel.LOW


def test_unknown_tool_fails_closed_to_high_risk():
    assert classify_risk("some_new_untested_tool") == RiskLevel.HIGH


def test_cost_estimate_is_nonzero_for_nonzero_tokens():
    assert estimate_cost(1000, 500) > 0


def test_low_risk_call_auto_executes():
    resp = client.post(
        "/agent/tool-call",
        json={
            "agent_id": "test-agent",
            "tool_name": "search_documents",
            "arguments": {"query": "test"},
            "estimated_input_tokens": 100,
            "estimated_output_tokens": 50,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "executed"


def test_high_risk_call_requires_approval():
    resp = client.post(
        "/agent/tool-call",
        json={
            "agent_id": "test-agent",
            "tool_name": "issue_refund",
            "arguments": {"amount": 100, "order_id": "ORD-1"},
            "estimated_input_tokens": 100,
            "estimated_output_tokens": 50,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "pending_approval"

    call_id = body["call_id"]
    approve_resp = client.post(
        f"/approve/{call_id}",
        json={"approved": True, "decided_by": "tester"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"


def test_double_resolving_a_call_is_rejected():
    resp = client.post(
        "/agent/tool-call",
        json={
            "agent_id": "test-agent",
            "tool_name": "delete_record",
            "arguments": {"record_id": "abc"},
            "estimated_input_tokens": 50,
            "estimated_output_tokens": 20,
        },
    )
    call_id = resp.json()["call_id"]
    client.post(f"/approve/{call_id}", json={"approved": False, "decided_by": "tester"})
    second = client.post(f"/approve/{call_id}", json={"approved": True, "decided_by": "tester"})
    assert second.status_code == 409

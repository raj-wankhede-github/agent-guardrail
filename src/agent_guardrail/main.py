"""
Agent Guardrail Wrapper -- FastAPI service.

Sits between an agent and its tools. Every tool call the agent wants to
make is routed through /agent/tool-call instead of being executed
directly. Depending on risk classification the call either:

  - executes immediately (LOW / MEDIUM risk), or
  - is parked as PENDING_APPROVAL (HIGH risk) until a human calls
    /approve/{call_id}

Every call, executed or pending, is written to the audit trail.

Run locally:
    uvicorn app.main:app --reload

Docs:
    http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable
from uuid import UUID

from fastapi import FastAPI, HTTPException

from .audit_store import audit_store
from .guardrail import evaluate_call
from .models import (
    ApprovalDecision,
    CallStatus,
    CostSummary,
    RiskLevel,
    ToolCallRecord,
    ToolCallRequest,
)

app = FastAPI(
    title="Agent Guardrail Wrapper",
    description=(
        "A minimal, reusable safety layer for LLM agents: risk-based "
        "human-approval gating, full audit trail, and per-call cost "
        "tracking. Designed to sit in front of ANY agent framework "
        "(LangChain, Bedrock Agents, custom loops)."
    ),
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# Tool registry -- in a real deployment each entry is the actual function
# that performs the side effect (send an email, hit an internal API, etc).
# Swapped here for stubs so the demo has no external dependencies.
# ---------------------------------------------------------------------------

def _tool_search_documents(**kwargs) -> dict:
    return {"result": f"stub search results for query={kwargs.get('query')}"}


def _tool_send_email(**kwargs) -> dict:
    return {"result": f"stub: email sent to {kwargs.get('to')}"}


def _tool_issue_refund(**kwargs) -> dict:
    return {"result": f"stub: refund of {kwargs.get('amount')} issued"}


TOOL_REGISTRY: dict[str, Callable[..., dict]] = {
    "search_documents": _tool_search_documents,
    "send_email": _tool_send_email,
    "issue_refund": _tool_issue_refund,
}


def _execute_tool(tool_name: str, arguments: dict) -> dict:
    handler = TOOL_REGISTRY.get(tool_name)
    if handler is None:
        return {"result": f"stub: no handler registered for '{tool_name}'"}
    return handler(**arguments)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post("/agent/tool-call", response_model=ToolCallRecord)
def submit_tool_call(request: ToolCallRequest) -> ToolCallRecord:
    """Agent calls this instead of invoking a tool directly."""
    risk, cost, notes = evaluate_call(
        request.tool_name,
        request.arguments,
        request.estimated_input_tokens,
        request.estimated_output_tokens,
    )

    record = ToolCallRecord(
        agent_id=request.agent_id,
        tool_name=request.tool_name,
        arguments=request.arguments,
        risk_level=risk,
        status=CallStatus.PENDING_APPROVAL,
        estimated_cost_usd=cost,
        guardrail_notes=notes,
    )

    if risk == RiskLevel.HIGH:
        record.status = CallStatus.PENDING_APPROVAL
    else:
        record.result = _execute_tool(request.tool_name, request.arguments)
        record.status = CallStatus.EXECUTED
        record.resolved_at = datetime.now(timezone.utc)
        record.resolved_by = "auto (low/medium risk)"

    audit_store.put(record)
    return record


@app.post("/approve/{call_id}", response_model=ToolCallRecord)
def resolve_pending_call(call_id: UUID, decision: ApprovalDecision) -> ToolCallRecord:
    """A human reviews a HIGH-risk call and approves or rejects it."""
    record = audit_store.get(call_id)
    if record is None:
        raise HTTPException(status_code=404, detail="call_id not found")
    if record.status != CallStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=409,
            detail=f"call is already resolved (status={record.status})",
        )

    record.resolved_at = datetime.now(timezone.utc)
    record.resolved_by = decision.decided_by

    if decision.approved:
        record.status = CallStatus.APPROVED
        record.result = _execute_tool(record.tool_name, record.arguments)
    else:
        record.status = CallStatus.REJECTED
        record.rejection_reason = decision.reason

    audit_store.put(record)
    return record


@app.get("/audit/log", response_model=list[ToolCallRecord])
def get_audit_log(agent_id: str | None = None) -> list[ToolCallRecord]:
    """Full audit trail, optionally filtered to one agent."""
    return audit_store.list(agent_id=agent_id)


@app.get("/audit/pending", response_model=list[ToolCallRecord])
def get_pending_calls() -> list[ToolCallRecord]:
    """Everything currently waiting on a human decision."""
    return [r for r in audit_store.list() if r.status == CallStatus.PENDING_APPROVAL]


@app.get("/costs/summary", response_model=CostSummary)
def get_cost_summary() -> CostSummary:
    records = audit_store.list()
    by_agent: dict[str, float] = {}
    by_tool: dict[str, float] = {}
    total = 0.0

    for r in records:
        total += r.estimated_cost_usd
        by_agent[r.agent_id] = by_agent.get(r.agent_id, 0.0) + r.estimated_cost_usd
        by_tool[r.tool_name] = by_tool.get(r.tool_name, 0.0) + r.estimated_cost_usd

    return CostSummary(
        total_calls=len(records),
        total_estimated_cost_usd=round(total, 6),
        cost_by_agent={k: round(v, 6) for k, v in by_agent.items()},
        cost_by_tool={k: round(v, 6) for k, v in by_tool.items()},
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}

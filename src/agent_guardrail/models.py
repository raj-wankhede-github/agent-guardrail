"""
Pydantic schemas shared across the guardrail wrapper.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class RiskLevel(str, Enum):
    LOW = "low"          # read-only, always auto-executed
    MEDIUM = "medium"     # writes to non-critical systems, auto-executed + logged
    HIGH = "high"          # irreversible / money / data-deletion -> requires human approval


class CallStatus(str, Enum):
    EXECUTED = "executed"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    BLOCKED = "blocked"          # blocked by guardrail policy, never reaches approval


class ToolCallRequest(BaseModel):
    """What an agent sends when it wants to invoke a tool."""
    agent_id: str = Field(..., description="Identifier of the calling agent/workflow")
    tool_name: str = Field(..., description="Name of the tool the agent wants to call")
    arguments: dict[str, Any] = Field(default_factory=dict)
    estimated_input_tokens: int = Field(0, ge=0)
    estimated_output_tokens: int = Field(0, ge=0)


class ToolCallRecord(BaseModel):
    """Full audit record for a single tool call, from request to resolution."""
    call_id: UUID = Field(default_factory=uuid4)
    agent_id: str
    tool_name: str
    arguments: dict[str, Any]
    risk_level: RiskLevel
    status: CallStatus
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None
    result: Optional[Any] = None
    rejection_reason: Optional[str] = None
    estimated_cost_usd: float = 0.0
    guardrail_notes: list[str] = Field(default_factory=list)


class ApprovalDecision(BaseModel):
    approved: bool
    decided_by: str
    reason: Optional[str] = None


class CostSummary(BaseModel):
    total_calls: int
    total_estimated_cost_usd: float
    cost_by_agent: dict[str, float]
    cost_by_tool: dict[str, float]

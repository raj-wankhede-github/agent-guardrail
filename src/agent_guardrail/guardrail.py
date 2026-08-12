"""
Core guardrail engine.

Three responsibilities, deliberately kept separate so each is easy to
swap out independently:

1. classify_risk()   -> decide whether a tool call needs human approval
2. estimate_cost()   -> attribute a $ cost to every call, before it runs
3. run_bedrock_guardrail() -> optional content/PII check via Amazon Bedrock
                               Guardrails (stubbed if AWS creds absent so
                               the demo runs anywhere)
"""
from __future__ import annotations

import os
from typing import Any

from .models import RiskLevel

# ---------------------------------------------------------------------------
# 1. Risk classification
# ---------------------------------------------------------------------------

# Tools that touch money, delete data, or send external communication are
# irreversible in practice -- even if the underlying system has a limited
# "undo". Treat them as HIGH risk by default. Extend this table per-project.
TOOL_RISK_TABLE: dict[str, RiskLevel] = {
    "search_documents": RiskLevel.LOW,
    "read_record": RiskLevel.LOW,
    "draft_email": RiskLevel.LOW,          # drafting is safe; sending is not
    "update_crm_note": RiskLevel.MEDIUM,
    "create_ticket": RiskLevel.MEDIUM,
    "send_email": RiskLevel.HIGH,
    "issue_refund": RiskLevel.HIGH,
    "delete_record": RiskLevel.HIGH,
    "transfer_funds": RiskLevel.HIGH,
    "modify_access_control": RiskLevel.HIGH,
}

DEFAULT_RISK_FOR_UNKNOWN_TOOL = RiskLevel.HIGH  # fail closed, not open


def classify_risk(tool_name: str) -> RiskLevel:
    """Unknown tools are treated as HIGH risk until explicitly classified.

    This is the single most important design decision in this file: a
    new/unrecognized tool name should never silently auto-execute.
    """
    return TOOL_RISK_TABLE.get(tool_name, DEFAULT_RISK_FOR_UNKNOWN_TOOL)


# ---------------------------------------------------------------------------
# 2. Cost estimation
# ---------------------------------------------------------------------------

# Rough per-1K-token USD pricing for illustration. Replace with live
# pricing lookups (or your provider's cost API) in production.
PRICE_PER_1K_INPUT_TOKENS_USD = 0.003
PRICE_PER_1K_OUTPUT_TOKENS_USD = 0.015


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    cost = (input_tokens / 1000) * PRICE_PER_1K_INPUT_TOKENS_USD
    cost += (output_tokens / 1000) * PRICE_PER_1K_OUTPUT_TOKENS_USD
    return round(cost, 6)


# ---------------------------------------------------------------------------
# 3. Bedrock Guardrails hook (optional content/PII/topic check)
# ---------------------------------------------------------------------------

BEDROCK_GUARDRAIL_ID = os.getenv("BEDROCK_GUARDRAIL_ID")
BEDROCK_GUARDRAIL_VERSION = os.getenv("BEDROCK_GUARDRAIL_VERSION", "DRAFT")


def run_bedrock_guardrail(text: str) -> tuple[bool, list[str]]:
    """Run text through Amazon Bedrock Guardrails if configured.

    Returns (passed, notes). If no guardrail is configured (e.g. running
    the demo locally with no AWS credentials), this is a no-op that always
    passes -- so the rest of the pipeline is fully runnable without AWS.
    """
    if not BEDROCK_GUARDRAIL_ID:
        return True, ["bedrock guardrail not configured; skipped"]

    try:
        import boto3  # imported lazily so boto3 isn't a hard dependency

        client = boto3.client("bedrock-runtime")
        response = client.apply_guardrail(
            guardrailIdentifier=BEDROCK_GUARDRAIL_ID,
            guardrailVersion=BEDROCK_GUARDRAIL_VERSION,
            source="INPUT",
            content=[{"text": {"text": text}}],
        )
        action = response.get("action", "NONE")
        passed = action != "GUARDRAIL_INTERVENED"
        notes = [f"bedrock guardrail action={action}"]
        return passed, notes
    except Exception as exc:  # noqa: BLE001 - surfaced to caller as a note
        # Fail closed: if the guardrail check itself errors, treat the
        # call as needing human review rather than silently proceeding.
        return False, [f"bedrock guardrail check failed: {exc}"]


def evaluate_call(
    tool_name: str, arguments: dict[str, Any], input_tokens: int, output_tokens: int
) -> tuple[RiskLevel, float, list[str]]:
    """Single entry point the API layer calls before executing anything."""
    risk = classify_risk(tool_name)
    cost = estimate_cost(input_tokens, output_tokens)

    notes: list[str] = []
    text_to_check = " ".join(str(v) for v in arguments.values())
    if text_to_check.strip():
        passed, guardrail_notes = run_bedrock_guardrail(text_to_check)
        notes.extend(guardrail_notes)
        if not passed:
            risk = RiskLevel.HIGH
            notes.append("escalated to HIGH risk due to guardrail check")

    return risk, cost, notes

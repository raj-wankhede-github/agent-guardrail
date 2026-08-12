"""
Minimal example: a "fake agent" that decides to call three tools of
increasing risk, routed entirely through the guardrail wrapper API.

Run the API first:
    uvicorn app.main:app --reload

Then, in another terminal:
    python examples/example_agent.py
"""
import requests

BASE_URL = "http://127.0.0.1:8000"
AGENT_ID = "demo-support-agent"


def call_tool(tool_name: str, arguments: dict, input_tokens=200, output_tokens=80):
    resp = requests.post(
        f"{BASE_URL}/agent/tool-call",
        json={
            "agent_id": AGENT_ID,
            "tool_name": tool_name,
            "arguments": arguments,
            "estimated_input_tokens": input_tokens,
            "estimated_output_tokens": output_tokens,
        },
    )
    resp.raise_for_status()
    return resp.json()


def approve_call(call_id: str, approved: bool, reason: str = ""):
    resp = requests.post(
        f"{BASE_URL}/approve/{call_id}",
        json={"approved": approved, "decided_by": "raj@example.com", "reason": reason},
    )
    resp.raise_for_status()
    return resp.json()


def main():
    print("1) LOW risk call -- should auto-execute")
    result = call_tool("search_documents", {"query": "refund policy"})
    print(f"   status={result['status']}  result={result.get('result')}\n")

    print("2) HIGH risk call -- should be parked for approval")
    pending = call_tool("issue_refund", {"amount": 4999, "order_id": "ORD-1234"})
    print(f"   status={pending['status']}  call_id={pending['call_id']}\n")

    print("3) Human reviews and approves it")
    approved = approve_call(pending["call_id"], approved=True)
    print(f"   status={approved['status']}  result={approved.get('result')}\n")

    print("4) Cost summary so far")
    costs = requests.get(f"{BASE_URL}/costs/summary").json()
    print(f"   {costs}")


if __name__ == "__main__":
    main()

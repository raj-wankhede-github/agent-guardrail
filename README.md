# Agent Guardrail Wrapper

A minimal, reusable safety layer that sits between an LLM agent and the
tools it calls — risk-based human-approval gating, a full audit trail, and
per-call cost tracking, in ~250 lines of FastAPI.

## Why this exists

Two numbers from 2026 industry reporting motivated this repo:

- Gartner expects **more than 40% of agentic AI projects to be cancelled by
  2027** — the main causes cited are unreliable actions, data exposure,
  runaway cost, and confidently wrong decisions.
- Enterprise deployments that include **audit trails and human-in-the-loop
  controls reduce compliance incidents by up to 73%**.

In other words: governance isn't a nice-to-have bolted on after an agent
works — it's the deployment condition that decides whether the agent
survives contact with production. Most teams building agents write this
logic once, badly, inside whatever framework they happen to be using. This
repo pulls it out into a standalone service so it's framework-agnostic and
reusable across every agent you build.

## What it does

Every tool call an agent wants to make is routed through one endpoint
instead of being executed directly:

1. **Classify risk** — LOW / MEDIUM / HIGH, based on a per-tool table.
   Unknown tools **fail closed** to HIGH risk rather than silently
   auto-executing — the single most important design decision here.
2. **Check cost** — every call is priced before it runs, so spend is
   visible per-agent and per-tool, not discovered at the end of the month.
3. **Optional content/PII check** — routes call arguments through Amazon
   Bedrock Guardrails if configured; no-ops cleanly if not, so the demo
   runs with zero AWS setup.
4. **Gate irreversible actions** — LOW/MEDIUM risk calls execute
   immediately; HIGH risk calls (sending money, deleting data, sending
   external comms) are parked until a human approves or rejects them.
5. **Log everything** — every call, executed or pending, is written to an
   audit trail with who/what/when/cost/risk-level, queryable via API.

## Architecture

```mermaid
flowchart TD
    A[Agent / LangChain / Bedrock Agent] -->|"POST /agent/tool-call"| B[Guardrail Wrapper API]
    B --> C{Risk classification}
    C -->|"tool not in registry"| H[HIGH risk\nfail closed]
    C -->|LOW / MEDIUM| D[Execute tool immediately]
    C -->|HIGH| E[Park as PENDING_APPROVAL]
    H --> E
    D --> F[Audit Trail]
    E --> F
    E -->|"human reviews via /audit/pending"| G[Human approves / rejects]
    G -->|approved| D
    G -->|rejected| F
    B -.->|optional| I[(Amazon Bedrock Guardrails\ncontent / PII check)]
    F --> J[/costs/summary/]
    F --> K[/audit/log/]
```

## Quickstart

```bash
git clone <this-repo>
cd agent-guardrail-wrapper
uv init .
uv sync

uvicorn app.main:app --reload
# API docs: http://127.0.0.1:8000/docs
```

In a second terminal, run the example agent:

```bash
python examples/example_agent.py
```

Expected output walks through: a LOW-risk call auto-executing, a
HIGH-risk call getting parked, a human approving it via the API, and a
live cost summary.

## API

| Endpoint | Purpose |
|---|---|
| `POST /agent/tool-call` | Agent submits a tool call for evaluation/execution |
| `POST /approve/{call_id}` | Human approves or rejects a pending HIGH-risk call |
| `GET /audit/log` | Full audit trail, optionally filtered by `agent_id` |
| `GET /audit/pending` | Everything currently waiting on a human decision |
| `GET /costs/summary` | Total and per-agent / per-tool cost breakdown |

## Extending the risk table

Edit `TOOL_RISK_TABLE` in `app/guardrail.py`:

```python
TOOL_RISK_TABLE: dict[str, RiskLevel] = {
    "search_documents": RiskLevel.LOW,
    "send_email": RiskLevel.HIGH,
    # add your own tools here
}
```

Any tool name not in this table is treated as HIGH risk by default
(`DEFAULT_RISK_FOR_UNKNOWN_TOOL`) — new tools require an explicit,
reviewed decision to loosen, never a silent default to "safe."

## Wiring in a real agent framework

This wrapper is intentionally framework-agnostic — it doesn't care whether
the caller is LangChain, a raw Bedrock Agent, or a hand-rolled loop. Point
your agent's tool-execution step at `POST /agent/tool-call` instead of
calling the tool directly, and handle the two possible outcomes:

- `status: "executed"` → use `result` immediately
- `status: "pending_approval"` → surface `call_id` to a human (Slack
  message, dashboard, email) and poll or webhook on resolution

## Productionizing

This repo ships with in-memory storage and stub tool handlers so it runs
anywhere with zero setup. To take it further:

- Swap `AuditStore` (`app/audit_store.py`) for a DynamoDB-backed
  implementation — the interface (`get` / `put` / `list`) is the only
  contract that matters.
- Replace the stub functions in `TOOL_REGISTRY` (`app/main.py`) with real
  tool implementations, or forward the call to your actual agent
  framework's tool executor.
- Set `BEDROCK_GUARDRAIL_ID` in `.env` to turn on the Amazon Bedrock
  Guardrails content/PII check (see `.env.example`).
- Add authentication in front of `/approve/*` — in this demo anyone can
  approve a pending call, which is fine for local testing and not fine
  for production.
- Deploy as a Lambda behind API Gateway for a serverless approval queue;
  push HIGH-risk pending calls to SNS/Slack for real-time human review.

## Tests

```bash
pytest tests/ -v
```

## License

MIT — see [LICENSE](LICENSE).

"""
Audit trail storage.

Ships with a thread-safe in-memory store so the demo runs with zero
infrastructure. Swap AuditStore for a DynamoDB-backed implementation in
production -- the interface (get/put/list) is the only contract that
matters, so nothing else in the app needs to change.
"""
from __future__ import annotations

import threading
from uuid import UUID

from .models import ToolCallRecord


class AuditStore:
    def __init__(self) -> None:
        self._records: dict[UUID, ToolCallRecord] = {}
        self._lock = threading.Lock()

    def put(self, record: ToolCallRecord) -> None:
        with self._lock:
            self._records[record.call_id] = record

    def get(self, call_id: UUID) -> ToolCallRecord | None: 
        with self._lock:
            return self._records.get(call_id)

    def list(self, agent_id: str | None = None) -> list[ToolCallRecord]:
        with self._lock:
            records = list(self._records.values())
        if agent_id:
            records = [r for r in records if r.agent_id == agent_id]
        return sorted(records, key=lambda r: r.created_at, reverse=True)


# Singleton used by the FastAPI app. In production, replace with a
# dependency-injected DynamoDB client (see README "Productionizing").
audit_store = AuditStore()

"""
Execution Observability & Experiment Recording (Phase 6).

Captures structured, secret-safe trace records across the full lifecycle:
workflow creation, worker dispatch, model allocation, model inference,
context construction, artifact reads/writes, dependency creation,
dependency invalidation, event publication/consumption, context refresh,
worker interruption/resumption, diagnosis decisions, confidence flags,
repair attempts, and validation results.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

_SENSITIVE_KEYS = frozenset({
    "api_key",
    "apikey",
    "secret",
    "password",
    "token",
    "authorization",
    "bearer",
    "private_key",
    "credential",
})


def _sanitize_details(data: dict[str, Any]) -> dict[str, Any]:
    """Redact any sensitive keys before storing observability records."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if any(s in str(k).lower() for s in _SENSITIVE_KEYS):
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = _sanitize_details(v)
        else:
            out[k] = v
    return out


class ObservabilityRecord(BaseModel):
    """Single structured trace record for reconstructing an AutoForge run."""

    record_id: str = Field(default_factory=lambda: f"obs_{uuid.uuid4().hex[:12]}")
    operation: str = Field(..., min_length=1)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    workflow_id: str | None = Field(default=None)
    task_id: str | None = Field(default=None)
    worker_id: str | None = Field(default=None)
    event_id: str | None = Field(default=None)
    artifact_id: str | None = Field(default=None)
    status: str = Field(default="ok")
    details: dict[str, Any] = Field(default_factory=dict)


class ObservabilityTraceRecorder:
    """Thread-safe in-memory trace recorder for run reconstruction and certification."""

    def __init__(self, *, max_records: int = 10000) -> None:
        self._lock = threading.RLock()
        self._max_records = max_records
        self._records: list[ObservabilityRecord] = []

    def record(
        self,
        operation: str,
        *,
        workflow_id: str | uuid.UUID | None = None,
        task_id: str | None = None,
        worker_id: str | None = None,
        event_id: str | uuid.UUID | None = None,
        artifact_id: str | uuid.UUID | None = None,
        status: str = "ok",
        details: dict[str, Any] | None = None,
    ) -> ObservabilityRecord:
        rec = ObservabilityRecord(
            operation=operation,
            workflow_id=str(workflow_id) if workflow_id is not None else None,
            task_id=task_id,
            worker_id=worker_id,
            event_id=str(event_id) if event_id is not None else None,
            artifact_id=str(artifact_id) if artifact_id is not None else None,
            status=status,
            details=_sanitize_details(dict(details or {})),
        )
        with self._lock:
            if len(self._records) >= self._max_records:
                self._records.pop(0)
            self._records.append(rec)
        return rec

    def query(
        self,
        *,
        operation: str | None = None,
        workflow_id: str | None = None,
        task_id: str | None = None,
        worker_id: str | None = None,
    ) -> list[ObservabilityRecord]:
        with self._lock:
            res = list(self._records)
        if operation is not None:
            res = [r for r in res if r.operation == operation]
        if workflow_id is not None:
            res = [r for r in res if r.workflow_id == workflow_id]
        if task_id is not None:
            res = [r for r in res if r.task_id == task_id]
        if worker_id is not None:
            res = [r for r in res if r.worker_id == worker_id]
        return res

    def all_records(self) -> list[ObservabilityRecord]:
        with self._lock:
            return list(self._records)

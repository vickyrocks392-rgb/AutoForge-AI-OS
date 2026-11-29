"""Deterministic Execution Snapshot Builder (Shared Projection Contract v1).

Implements Gate 0.1 Freeze Sections 7 & 10.3:
- Reconstructs ExecutionSnapshot exclusively from UiEventStore envelopes.
- Shares identical state-transition semantics with the frontend reducer
  (verified against tests/fixtures/phase21_projection_fixtures.json).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from autoforge_api.event_journal import UiEventEnvelope

SNAPSHOT_SCHEMA_VERSION = 1
PROJECTION_VERSION = 1
EVENT_SCHEMA_VERSION = 1

_TERMINAL_STATUSES = frozenset({"FINISHED", "FAILED", "CANCELLED"})


class ExecutionSnapshotBuilder:
    """Pure deterministic folder from ordered UiEventEnvelopes to ExecutionSnapshot."""

    @staticmethod
    def fold(
        envelopes: Sequence[UiEventEnvelope | Dict[str, Any]],
        *,
        execution_id: str,
        snapshot_seq: int = 0,
        snapshot_exec_seq: int = 0,
        min_available_seq: int = 0,
        min_available_exec_seq: int = 0,
        observability_degraded: bool = False,
        incomplete_history: bool = False,
    ) -> Dict[str, Any]:
        state: Dict[str, Any] = {
            "snapshot_schema_version": SNAPSHOT_SCHEMA_VERSION,
            "projection_version": PROJECTION_VERSION,
            "event_schema_version": EVENT_SCHEMA_VERSION,
            "execution_id": execution_id,
            "project_id": None,
            "correlation_id": None,
            "project_name": None,
            "snapshot_seq": snapshot_seq,
            "snapshot_exec_seq": snapshot_exec_seq,
            "min_available_seq": min_available_seq,
            "min_available_exec_seq": min_available_exec_seq,
            "observability_degraded": observability_degraded,
            "incomplete_history": incomplete_history,
            "status": "CREATED",
            "stages": [],
            "workers": {},
            "mlx_calls": [],
            "tool_calls": [],
            "approvals": [],
            "reviews": [],
            "artifacts": [],
            "errors": [],
            "raw_events": [],
        }

        seen_event_ids: set[str] = set()
        last_exec_seq = 0
        stage_index: Dict[str, Dict[str, Any]] = {}

        for item in envelopes:
            env = item.to_dict() if isinstance(item, UiEventEnvelope) else dict(item)
            ev_id = str(env.get("event_id") or "")
            exec_seq = int(env.get("exec_seq") or 0)

            # Idempotent duplicate suppression
            if ev_id and ev_id in seen_event_ids:
                continue
            if exec_seq > 0 and exec_seq <= last_exec_seq:
                continue
            if ev_id:
                seen_event_ids.add(ev_id)
            if exec_seq > 0:
                last_exec_seq = exec_seq

            if state["project_id"] is None and env.get("project_id"):
                state["project_id"] = env.get("project_id")
            if state["correlation_id"] is None and env.get("correlation_id"):
                state["correlation_id"] = env.get("correlation_id")

            payload = env.get("payload") or {}
            ev_type = str(env.get("event_type") or "")
            t_kind = payload.get("telemetry_kind")
            is_terminal = state["status"] in _TERMINAL_STATUSES

            # Always record compact raw_events entry
            state["raw_events"].append({
                "seq": env.get("seq"),
                "exec_seq": exec_seq,
                "event_id": ev_id,
                "event_type": ev_type,
                "source_subsystem": env.get("source_subsystem"),
                "occurred_at": env.get("occurred_at"),
                "telemetry_kind": t_kind,
            })

            if t_kind == "unmapped_engine_event":
                # Unknown PowerEngine event: preserved in raw_events, never mutates status
                continue

            if t_kind == "mlx_inference":
                state["mlx_calls"].append({
                    "invocation_id": payload.get("invocation_id"),
                    "phase": payload.get("phase"),
                    "model": payload.get("model"),
                    "endpoint": payload.get("endpoint"),
                    "prompt_tokens": payload.get("prompt_tokens"),
                    "completion_tokens": payload.get("completion_tokens"),
                    "duration_ms": payload.get("duration_ms"),
                    "http_status": payload.get("http_status"),
                    "outcome": payload.get("outcome"),
                })
                continue

            if t_kind == "tool_call":
                state["tool_calls"].append({
                    "tool_name": payload.get("tool_name"),
                    "call_id": payload.get("call_id"),
                    "phase": payload.get("phase"),
                    "worker_id": payload.get("worker_id"),
                    "duration_ms": payload.get("duration_ms"),
                    "status": payload.get("status"),
                })
                continue

            # Project lifecycle transitions (terminal states are immutable)
            if not is_terminal:
                if ev_type == "project.created":
                    state["status"] = "CREATED"
                    if payload.get("project_name"):
                        state["project_name"] = payload.get("project_name")
                elif ev_type == "project.planning":
                    state["status"] = "PLANNING"
                elif ev_type in {"project.started", "project.running", "project.resumed"}:
                    state["status"] = "RUNNING"
                elif ev_type == "project.paused":
                    state["status"] = "PAUSED"
                elif ev_type == "project.reviewing":
                    state["status"] = "REVIEWING"
                elif ev_type == "project.cancelling":
                    state["status"] = "CANCELLING"
                elif ev_type == "project.cancelled":
                    state["status"] = "CANCELLED"
                elif ev_type == "project.finished":
                    state["status"] = "FINISHED"
                elif ev_type == "project.failed":
                    state["status"] = "FAILED"
                elif ev_type == "recovery.started":
                    state["status"] = "REMEDIATING"
                elif ev_type == "recovery.completed" and state["status"] == "REMEDIATING":
                    state["status"] = "RUNNING"

            # Stage / Task / Worker updates
            if ev_type in {"task.created", "task.started", "task.completed", "task.failed"}:
                stage_name = str(payload.get("stage") or payload.get("task_id") or ev_type)
                entry = stage_index.get(stage_name)
                if entry is None:
                    entry = {"stage": stage_name, "status": "pending", "worker_id": payload.get("worker_id")}
                    stage_index[stage_name] = entry
                    state["stages"].append(entry)
                if ev_type == "task.started":
                    entry["status"] = "running"
                elif ev_type == "task.completed":
                    entry["status"] = "completed"
                elif ev_type == "task.failed":
                    entry["status"] = "failed"
                    if payload.get("error"):
                        entry["error"] = payload.get("error")
                if payload.get("worker_id"):
                    wid = str(payload["worker_id"])
                    entry["worker_id"] = wid
                    state["workers"][wid] = {
                        "worker_id": wid,
                        "worker_type": payload.get("worker_type"),
                        "status": entry["status"],
                    }

            if ev_type in {"approval.required", "approval.decided"}:
                state["approvals"].append({
                    "event_type": ev_type,
                    "stage": payload.get("stage"),
                    "decision": payload.get("decision"),
                    "occurred_at": env.get("occurred_at"),
                })

            if ev_type.startswith("review."):
                state["reviews"].append({
                    "event_type": ev_type,
                    "occurred_at": env.get("occurred_at"),
                    "payload": payload,
                })

            if ev_type in {"artifact.created", "artifact.updated"}:
                state["artifacts"].append({
                    "artifact_id": payload.get("artifact_id"),
                    "name": payload.get("name"),
                    "sha256": payload.get("sha256"),
                    "event_type": ev_type,
                })

            if ev_type in {"failure.detected", "recovery.failed"}:
                state["errors"].append({
                    "event_type": ev_type,
                    "error": payload.get("error") or payload.get("reason") or "Failure detected",
                    "occurred_at": env.get("occurred_at"),
                })

        return state

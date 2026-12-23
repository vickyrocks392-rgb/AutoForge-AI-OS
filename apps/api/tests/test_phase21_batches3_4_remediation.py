"""Phase 21 Batches 3 & 4 tests: truthful terminal states, sync fallback guard, cancellation registry & worker propagation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
import uuid

import pytest

from autoforge_api.cancellation import CancellationToken, ExecutionTaskRegistry
from autoforge_api.models import IntentExecutionRequest
from autoforge_api.service import AutoForgeApiService
from autoforge_execution.loop import EngineeringLoop
from autoforge_execution.context import ExecutionContext
from autoforge_execution.models import WorkerType
from autoforge_execution.worker import EngineeringWorker
from autoforge_workflows.models import TaskDefinition
from autoforge_events.event_types import EventType


def test_task_registry_lookup_terminal_idempotency_and_bounded_eviction() -> None:
    reg = ExecutionTaskRegistry(max_terminal_entries=3)

    p1 = uuid.uuid4()
    c1 = uuid.uuid4()
    t1 = CancellationToken(execution_id="exec-1")
    reg.register("exec-1", p1, c1, t1)
    assert reg.resolve_token(execution_id="exec-1") is t1
    assert reg.resolve_token(project_id=str(p1)) is t1

    reg.mark_terminal("exec-1", "COMPLETED")
    assert reg.resolve_token(execution_id="exec-1") is None
    assert reg.get_terminal_status("exec-1") == "COMPLETED"
    assert reg.get_terminal_status(str(p1)) == "COMPLETED"

    # Active entry is gone after terminal state; terminal status stays recorded
    assert reg.get("exec-1") is None
    assert reg.get_terminal_status("exec-1") == "COMPLETED"

    # Bounded LRU eviction of terminal history
    for i in range(2, 6):
        pi = uuid.uuid4()
        ci = uuid.uuid4()
        ti = CancellationToken(execution_id=f"exec-{i}")
        reg.register(f"exec-{i}", pi, ci, ti)
        reg.mark_terminal(f"exec-{i}", "FAILED")

    assert reg.get_terminal_status("exec-1") is None
    assert reg.get_terminal_status("exec-2") is None
    assert reg.get_terminal_status("exec-3") == "FAILED"
    assert reg.get_terminal_status("exec-4") == "FAILED"
    assert reg.get_terminal_status("exec-5") == "FAILED"


@pytest.mark.parametrize(
    ("kernel_exec_status", "expected_api_status", "expect_finished_event"),
    [
        ("FAILED", "FAILED", False),
        ("REMEDIATE", "FAILED", False),
        ("ESCALATED", "ESCALATED", False),
        ("CANCELLED", "CANCELLED", False),
        ("CREATED", "FAILED", False),
        ("FINISHED", "COMPLETED", True),
    ],
)
def test_async_pipeline_maps_canonical_terminal_states_truthfully(
    tmp_path: Path,
    monkeypatch: Any,
    kernel_exec_status: str,
    expected_api_status: str,
    expect_finished_event: bool,
) -> None:
    svc = AutoForgeApiService(data_dir=str(tmp_path / "data"))

    async def _fake_submit_request(req: Any, execute: bool = True) -> dict[str, Any]:
        # Verify live CancellationToken never leaked into Request.configuration
        json.dumps(req.configuration)
        assert "cancellation_token" not in req.configuration
        return {
            "status": "created",
            "project_id": "proj-truth-001",
            "execution_status": kernel_exec_status,
            "summary": f"Kernel finished with {kernel_exec_status}",
            "validation_result": {"passed": kernel_exec_status == "FINISHED"},
        }

    monkeypatch.setattr(svc.system.kernel, "submit_request", _fake_submit_request)

    published_events: list[str] = []
    svc.system.events.subscribe(
        lambda ev: published_events.append(getattr(ev.event_type, "value", str(ev.event_type))),
    )

    resp = asyncio.run(
        svc.execute_intent_pipeline_async(
            IntentExecutionRequest(prompt="Build a CLI calculator", execute=True)
        )
    )

    assert resp.status == expected_api_status
    if not expect_finished_event:
        assert EventType.PROJECT_FINISHED.value not in published_events


def test_sync_pipeline_never_falls_back_on_canonical_failure_and_marks_unrouted_fallback(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    svc = AutoForgeApiService(data_dir=str(tmp_path / "data_sync"))

    async def _fake_failed_submit(req: Any, execute: bool = True) -> dict[str, Any]:
        return {
            "status": "created",
            "project_id": "proj-sync-fail",
            "execution_status": "FAILED",
            "summary": "Canonical execution failed",
            "validation_result": {"passed": False},
        }

    monkeypatch.setattr(svc.system.kernel, "submit_request", _fake_failed_submit)
    fail_resp = svc.execute_intent_pipeline(
        IntentExecutionRequest(prompt="Build a failing app", execute=True)
    )
    assert fail_resp.status == "FAILED"
    assert fail_resp.output_preview.get("non_canonical_fallback") is not True

    # When no canonical execution occurred (execute=False or unrouted), fallback is marked non-canonical
    async def _fake_created_only(req: Any, execute: bool = True) -> dict[str, Any]:
        return {
            "status": "created",
            "project_id": str(uuid.uuid4()),
        }

    monkeypatch.setattr(svc.system.kernel, "submit_request", _fake_created_only)
    fallback_resp = svc.execute_intent_pipeline(
        IntentExecutionRequest(prompt="Build a calculator app", execute=False)
    )
    assert fallback_resp.output_preview.get("non_canonical_fallback") is True


def test_worker_cancellation_observes_registry_across_thread() -> None:
    reg = ExecutionTaskRegistry()
    p_uuid = uuid.uuid4()
    c_uuid = uuid.uuid4()
    token = CancellationToken(execution_id="exec-worker-1")
    reg.register("exec-worker-1", p_uuid, c_uuid, token)

    worker = EngineeringWorker(
        worker_id="w-1",
        worker_type=WorkerType.CODING,
        environment=object(),
        ai_provider=object(),
    )
    loop = EngineeringLoop(environment=object(), ai_provider=object())
    ctx = ExecutionContext(
        project_id=str(p_uuid),
        execution_id="exec-worker-1",
        correlation_id=str(c_uuid),
        task_id="task-1",
        task_name="Test task",
        task_description="Test",
        workspace_root=Path("."),
    )
    task_def = TaskDefinition(
        task_id="task-1",
        name="Test task",
        description="Test",
        metadata={"execution_id": "exec-worker-1", "project_id": str(p_uuid)},
    )

    token.cancel("cancelled before worker run")
    passed, _artifacts, _evaluation = asyncio.run(
        worker.execute_task(
            ctx,
            cancellation_lookup=reg.resolve_token,
        )
    )
    assert passed is False

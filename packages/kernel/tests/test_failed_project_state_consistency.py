"""Regression tests for Phase 2 failed project-state consistency in Kernel."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from autoforge_kernel.kernel import Kernel


class _FakeWorkflow:
    def __init__(self, workflow_id: uuid.UUID) -> None:
        self.workflow_id = workflow_id


class _FakeRuntimeStateManager:
    def __init__(self) -> None:
        self.transitions: list[dict[str, Any]] = []
        self.status = "planning"
        self.metadata: dict[str, Any] = {}

    async def transition_state(
        self,
        project_id: uuid.UUID,
        new_status: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.status = new_status
        if metadata:
            self.metadata.update(metadata)
        self.transitions.append({"status": new_status, "metadata": metadata})

    async def get_project_state(self, project_id: uuid.UUID) -> dict[str, Any]:
        return {"status": self.status, "metadata": self.metadata}


class _FakeEventBus:
    def __init__(self) -> None:
        self.events: list[Any] = []

    async def publish(self, event: Any) -> None:
        self.events.append(event)


class _FakeOrchestrationEngine:
    def __init__(self, loop_results: list[dict[str, Any]]) -> None:
        self._loop_results = loop_results

    async def orchestrate(self, project_id: uuid.UUID, workflow: Any) -> list[dict[str, Any]]:
        return self._loop_results


class _FakeCompletionModule:
    def __init__(self, validation_result: dict[str, Any], finalize_result: dict[str, Any]) -> None:
        self._validation_result = validation_result
        self._finalize_result = finalize_result

    async def validate_completion(self, project_id: uuid.UUID) -> dict[str, Any]:
        return dict(self._validation_result)

    async def finalize_project(self, project_id: uuid.UUID) -> dict[str, Any]:
        return dict(self._finalize_result)


def _make_kernel(
    *,
    loop_results: list[dict[str, Any]],
    validation_result: dict[str, Any],
    finalize_result: dict[str, Any],
) -> tuple[Kernel, uuid.UUID, _FakeRuntimeStateManager, _FakeEventBus]:
    kernel = Kernel.__new__(Kernel)
    pid = uuid.uuid4()
    wf_id = uuid.uuid4()
    rt = _FakeRuntimeStateManager()
    bus = _FakeEventBus()

    kernel.active_projects = {
        pid: {
            "executable_workflow": _FakeWorkflow(wf_id),
            "workflow_id": wf_id,
            "correlation_id": uuid.uuid4(),
        }
    }
    kernel.orchestration_engine = _FakeOrchestrationEngine(loop_results)
    kernel.runtime_state_manager = rt
    kernel.event_bus = bus
    kernel.completion_module = _FakeCompletionModule(validation_result, finalize_result)
    kernel.infrastructure_coordinator = None
    kernel.learning_engine = None
    return kernel, pid, rt, bus


@pytest.mark.asyncio
async def test_failed_loop_transitions_runtime_state_to_failed_and_preserves_evidence() -> None:
    kernel, pid, rt, bus = _make_kernel(
        loop_results=[{"loop_type": "coding", "status": "failed", "passed": False}],
        validation_result={"valid": True, "execution_success": True, "errors": []},
        finalize_result={"success": False},
    )

    res = await kernel.execute_project(pid)

    assert res["status"] == "failed"
    assert res["execution_success"] is False
    assert res["validation_result"]["valid"] is False
    assert rt.status == "failed"
    assert rt.metadata["execution_success"] is False
    assert rt.metadata["validation_result"]["valid"] is False
    assert any(getattr(e, "event_type", None) and "failed" in str(e.event_type).lower() for e in bus.events)


@pytest.mark.asyncio
async def test_blocked_final_review_transitions_state_to_failed_and_keeps_findings() -> None:
    findings = [{"severity": "high", "category": "code", "description": "3 failures, 0 errors of 108 tests."}]
    kernel, pid, rt, _ = _make_kernel(
        loop_results=[{"loop_type": "coding", "status": "complete", "passed": True}],
        validation_result={"valid": True, "execution_success": True, "errors": []},
        finalize_result={
            "success": False,
            "error": "Final review did not approve the project",
            "review_gate": {
                "approved": False,
                "reason": "Final review decision: changes_requested.",
                "findings": findings,
            },
            "validation_result": {
                "valid": False,
                "execution_success": True,
                "deterministic_validation_passed": False,
                "errors": ["Deterministic validation not passed"],
            },
        },
    )

    res = await kernel.execute_project(pid)

    assert res["status"] == "failed"
    assert res["execution_success"] is True
    assert res["deterministic_validation_passed"] is False
    assert res["review_gate_approved"] is False
    assert res["review_result"]["findings"] == findings
    assert rt.status == "failed"
    assert rt.metadata["review_gate_approved"] is False
    assert rt.metadata["review_result"]["findings"] == findings


@pytest.mark.asyncio
async def test_successful_execution_preserves_finished_state_and_flags() -> None:
    kernel, pid, rt, _ = _make_kernel(
        loop_results=[{"loop_type": "coding", "status": "complete", "passed": True}],
        validation_result={"valid": True, "execution_success": True, "errors": []},
        finalize_result={
            "success": True,
            "review_gate": {"approved": True, "reason": "Approved"},
            "validation_result": {
                "valid": True,
                "execution_success": True,
                "deterministic_validation_passed": True,
                "errors": [],
            },
        },
    )

    res = await kernel.execute_project(pid)

    assert res["status"] == "finished"
    assert res["execution_success"] is True
    assert res["deterministic_validation_passed"] is True
    assert res["review_gate_approved"] is True
    assert rt.status == "completing"  # finalize_project stub doesn't transition to finished itself
    assert rt.status != "failed"

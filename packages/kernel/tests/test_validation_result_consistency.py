"""Regression tests for validation_result / execution_success consistency.

Verifies that:
- Failed mandatory deterministic validation marks valid=False and
  deterministic_validation_passed=False without conflating execution_success.
- Inconclusive mandatory deterministic validation (passed=None or missing) fails
  closed even when the review engine returns APPROVED.
- Passed mandatory deterministic validation marks deterministic_validation_passed=True.
- Review rejection does not mask a failed deterministic validation inside
  finalize_result.validation_result.
- Kernel.execute_project marks execution_success=False and valid=False when a
  loop reports status="failed" or passed=False.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from autoforge_kernel.completion import DefaultCompletionModule
from autoforge_kernel.kernel import Kernel


def _make_runtime(state: dict | None = None):
    rt = MagicMock()
    rt.get_project = AsyncMock(return_value={"project_id": uuid.uuid4()})
    rt.get_project_state = AsyncMock(return_value=state or {})
    rt.transition_state = AsyncMock(return_value=None)
    return rt


def _make_evidence():
    collector = MagicMock()
    collector.has_catalog = True
    collector.collect = MagicMock(return_value={"app.py": "print('ok')"})
    return collector


def _make_review(approved: bool, decision: str):
    engine = MagicMock()
    engine.review_project = AsyncMock(
        return_value={"approved": approved, "decision": decision, "status": decision}
    )
    return engine


def _make_validation(result: dict | None):
    port = MagicMock()
    port.validate_project = AsyncMock(return_value=result)
    return port


@pytest.mark.asyncio
async def test_failed_mandatory_validation_updates_validation_result_not_execution_success():
    rt = _make_runtime({"failed_count": 0})
    mod = DefaultCompletionModule(
        review_engine=_make_review(True, "approved"),
        runtime_state_manager=rt,
        evidence_collector=_make_evidence(),
        validation_port=_make_validation(
            {
                "required": True,
                "performed": True,
                "passed": False,
                "reason": "Verification command exited 1",
            }
        ),
    )

    res = await mod.finalize_project(uuid.uuid4())

    assert res["success"] is False
    assert res["error"] == "Deterministic validation failed"
    vr = res["validation_result"]
    assert vr["valid"] is False
    assert vr["deterministic_validation_passed"] is False
    assert vr["quality_gates_passed"] is False
    # Distinct semantics: execution_success reflects task/loop failures, not overwritten here
    assert vr["execution_success"] is True
    assert any("Verification command exited 1" in e for e in vr["errors"])


@pytest.mark.asyncio
async def test_inconclusive_mandatory_validation_fails_closed():
    rt = _make_runtime({"failed_count": 0})
    mod = DefaultCompletionModule(
        review_engine=_make_review(True, "approved"),
        runtime_state_manager=rt,
        evidence_collector=_make_evidence(),
        validation_port=_make_validation(
            {
                "required": True,
                "performed": False,
                "passed": None,
                "reason": "Verification result inconclusive",
            }
        ),
    )

    res = await mod.finalize_project(uuid.uuid4())

    assert res["success"] is False
    assert res["error"] == "Deterministic validation failed"
    assert res["validation_result"]["valid"] is False
    assert res["validation_result"]["deterministic_validation_passed"] is False
    assert res["review_gate"]["overridden_by"] == "deterministic_validation_gate"


@pytest.mark.asyncio
async def test_review_rejection_preserves_findings_and_failed_validation_truth():
    rt = _make_runtime({"failed_count": 0})
    review = MagicMock()
    review.review_project = AsyncMock(
        return_value={
            "approved": False,
            "decision": "changes_requested",
            "status": "changes_requested",
            "findings": [
                {
                    "title": "Required Files",
                    "description": "Missing required file(s): README.md",
                    "severity": "high",
                    "category": "documentation",
                    "blocking": False,
                }
            ],
            "findings_count": 1,
        }
    )
    mod = DefaultCompletionModule(
        review_engine=review,
        runtime_state_manager=rt,
        evidence_collector=_make_evidence(),
        validation_port=_make_validation(
            {
                "required": True,
                "performed": True,
                "passed": False,
                "reason": "2 tests failed",
            }
        ),
    )

    res = await mod.finalize_project(uuid.uuid4())

    assert res["success"] is False
    assert res["error"] == "Final review did not approve the project"
    assert res["validation_result"]["valid"] is False
    assert res["validation_result"]["deterministic_validation_passed"] is False
    assert res["validation"]["passed"] is False
    assert res["review_gate"]["findings_count"] == 1
    assert res["review_gate"]["findings"][0]["title"] == "Required Files"
    assert "README.md" in res["review_gate"]["findings"][0]["description"]


@pytest.mark.asyncio
async def test_passed_mandatory_validation_records_pass_cleanly():
    rt = _make_runtime({"failed_count": 0})
    mod = DefaultCompletionModule(
        review_engine=_make_review(True, "approved"),
        runtime_state_manager=rt,
        evidence_collector=_make_evidence(),
        validation_port=_make_validation(
            {
                "required": True,
                "performed": True,
                "passed": True,
                "reason": "All 5 tests passed",
            }
        ),
    )

    res = await mod.finalize_project(uuid.uuid4())

    assert res["success"] is True
    assert res["validation_result"]["valid"] is True
    assert res["validation_result"]["deterministic_validation_passed"] is True
    assert res["validation_result"]["execution_success"] is True
    assert res["validation_result"]["quality_gates_vacuous"] is False


@pytest.mark.asyncio
async def test_kernel_execute_project_marks_execution_success_false_on_failed_loop():
    pid = uuid.uuid4()
    wf_id = uuid.uuid4()
    rt = MagicMock()
    rt.get_project = AsyncMock(return_value={"project_id": pid})
    rt.get_project_state = AsyncMock(
        return_value={"status": "planned", "executable_workflow": {"workflow_id": str(wf_id)}}
    )
    rt.transition_state = AsyncMock(return_value=None)

    orch = MagicMock()
    orch.orchestrate = AsyncMock(
        return_value=[
            {"loop_type": "architecture", "status": "complete", "passed": True},
            {"loop_type": "coding", "status": "failed", "passed": False},
        ]
    )

    comp = MagicMock()
    comp.validate_completion = AsyncMock(
        return_value={
            "valid": True,
            "execution_success": True,
            "quality_gates_passed": True,
            "errors": [],
            "warnings": [],
        }
    )
    comp.finalize_project = AsyncMock()

    k = Kernel(
        runtime_state_manager=rt,
        orchestration_engine=orch,
        completion_module=comp,
    )
    k.active_projects[pid] = {
        "project_id": pid,
        "workflow_id": wf_id,
        "executable_workflow": MagicMock(workflow_id=wf_id),
        "correlation_id": uuid.uuid4(),
    }

    res = await k.execute_project(pid)

    assert res["status"] == "failed"
    assert res["validation_result"]["execution_success"] is False
    assert res["validation_result"]["valid"] is False
    assert any("coding" in e for e in res["validation_result"]["errors"])
    comp.finalize_project.assert_not_awaited()

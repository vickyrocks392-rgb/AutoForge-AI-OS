"""Phase 21 Batch 4 tests: metadata propagation in AIInfrastructureAdapter & NON_RETRYABLE cancellation."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
import uuid

from autoforge_ai_infrastructure.continuity import DefaultFailureClassifier, FailureClassification
from autoforge_ai_infrastructure.errors import ExecutionFailedError
from autoforge_execution.ai_adapter import AIInfrastructureAdapter
from autoforge_execution.context import ExecutionContext
from autoforge_execution.models import WorkerType
from autoforge_workflows.models import TaskDefinition


def test_execution_context_preserves_ids_from_task_definition(tmp_path: Path) -> None:
    proj_uuid = uuid.uuid4()
    corr_uuid = uuid.uuid4()
    task_def = TaskDefinition(
        task_id="t-meta-1",
        name="Meta Task",
        description="Verify metadata",
        metadata={
            "execution_id": "exec-meta-1",
            "project_id": str(proj_uuid),
            "correlation_id": str(corr_uuid),
        },
    )
    ctx = ExecutionContext.from_task_definition(task_def, workspace_root=tmp_path)
    assert ctx.execution_id == "exec-meta-1"
    assert ctx.project_id == proj_uuid
    assert ctx.correlation_id == corr_uuid


def test_ai_adapter_propagates_metadata_without_live_tokens(tmp_path: Path) -> None:
    captured_requests: list[Any] = []

    class _FakeExecutor:
        async def execute_with_continuity(self, request: Any, routing: Any = None) -> Any:
            return await self.execute(request, routing)

        async def execute(self, request: Any, routing: Any = None) -> Any:
            captured_requests.append(request)

            class _Res:
                success = True
                output = {
                    "plan": "step 1",
                    "plan_summary": "ok",
                    "steps": ["step 1"],
                    "file_edits": [{"path": "a.py", "content": "x = 1\n"}],
                    "root_cause": "none",
                    "affected_files": ["a.py"],
                    "suggested_fix": "none",
                    "confidence": 0.9,
                }
                error = None
                metadata = {}

            return _Res()

    adapter = AIInfrastructureAdapter(
        router=object(),
        model_executor=_FakeExecutor(),
        allow_deterministic_fallback=False,
    )
    ctx = ExecutionContext(
        project_id="proj-ai-1",
        execution_id="exec-ai-1",
        correlation_id="corr-ai-1",
        task_id="task-ai-1",
        task_name="AI Task",
        task_description="Test",
        workspace_root=tmp_path,
        attempt_number=2,
    )

    async def _run_all() -> None:
        await adapter.generate_plan(ctx)
        await adapter.generate_implementation(ctx, {"steps": ["step 1"]})
        diag = await adapter.diagnose_failure(ctx, "AssertionError")
        await adapter.generate_repair(ctx, diag)

    asyncio.run(_run_all())

    assert len(captured_requests) == 4
    expected_stages = ["PLAN", "IMPLEMENT", "DIAGNOSE", "REPAIR"]
    for req, stage in zip(captured_requests, expected_stages):
        params = req.parameters
        assert params["execution_id"] == "exec-ai-1"
        assert params["project_id"] == "proj-ai-1"
        assert params["correlation_id"] == "corr-ai-1"
        assert params["stage"] == stage
        assert params["attempt_number"] == 2
        assert "cancellation_token" not in params


def test_failure_classifier_marks_cancelled_execution_non_retryable() -> None:
    classifier = DefaultFailureClassifier()
    err = ExecutionFailedError("Execution cancelled by user", details={"cancelled": True})
    assert classifier.classify(err) == FailureClassification.NON_RETRYABLE

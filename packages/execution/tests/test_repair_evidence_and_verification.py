"""Regression tests for defects surfaced by the live-LLM SemVer experiment.

Covers:
1. EngineeringLoop.run honours input_data["verification_commands"] directly
   (so EngineeringWorker and direct loop callers do not silently evaluate
   INCONCLUSIVE when a project declares verification_command).
2. EngineeringLoop.run records written files in context.project_files and
   context.file_contents so diagnose_failure and generate_repair see the
   actual failing source.
3. AIInfrastructureAdapter.generate_repair includes diagnosis, last_evaluation,
   and affected file contents in the repair prompt, forwards max_tokens, and
   reports truthful parse/truncation diagnostics instead of a generic
   "was not configured" error when no file_edits can be extracted.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from autoforge_execution.ai_adapter import AIInfrastructureAdapter, AIEngineeringProvider
from autoforge_execution.context import ExecutionContext
from autoforge_execution.environment import WorkspaceEnvironment
from autoforge_execution.loop import EngineeringLoop
from autoforge_execution.models import (
    DiagnosisReport,
    EvaluationResult,
    EvaluationStatus,
    LoopConfig,
    TestResultSummary,
)
from autoforge_workflows.models import TaskDefinition


class _CaptureAI(AIEngineeringProvider):
    def __init__(self) -> None:
        self.diag_project_files: list[str] = []
        self.diag_file_contents: dict[str, str] = {}
        self.repair_called = False

    async def generate_plan(self, context: ExecutionContext) -> str:
        return "plan"

    async def generate_implementation(
        self, context: ExecutionContext, plan: str
    ) -> list[dict]:
        return [{"path": "mod.py", "content": "def add(a, b):\n    return a - b\n"}]

    async def diagnose_failure(
        self, context: ExecutionContext, failure_evidence: dict
    ) -> DiagnosisReport:
        self.diag_project_files = list(context.project_files)
        self.diag_file_contents = dict(context.file_contents)
        return DiagnosisReport(
            root_cause="subtracted instead of adding",
            failure_mechanism="AssertionError",
            affected_files=["mod.py"],
            suggested_fix="return a + b",
            confidence_score=0.95,
        )

    async def generate_repair(
        self, context: ExecutionContext, diagnosis: DiagnosisReport
    ) -> list[dict]:
        self.repair_called = True
        return [{"path": "mod.py", "content": "def add(a, b):\n    return a + b\n"}]


@pytest.mark.asyncio
async def test_loop_honours_input_data_verification_commands_and_tracks_written_files(
    tmp_path: Path,
):
    env = WorkspaceEnvironment(tmp_path)
    env.filesystem.write_text(
        "test_mod.py",
        "from mod import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
    )
    ai = _CaptureAI()
    loop = EngineeringLoop(
        environment=env,
        ai_provider=ai,
        config=LoopConfig(max_iterations=3, timeout_seconds=30.0),
    )
    task_def = TaskDefinition(
        task_id="task-verify-key",
        name="Add",
        description="Implement add(a, b).",
        input_data={
            "verification_commands": [[sys.executable, "-m", "pytest", "test_mod.py", "-q"]],
        },
    )
    context = ExecutionContext.from_task_definition(task_def, env.root)

    passed, _artifacts, final_eval = await loop.run(context, worker_id="w-1")

    assert passed is True
    assert final_eval is not None and final_eval.status == EvaluationStatus.PASSED
    assert ai.repair_called is True
    assert "mod.py" in ai.diag_project_files
    assert "return a - b" in ai.diag_file_contents["mod.py"]


@pytest.mark.asyncio
async def test_generate_repair_includes_eval_and_file_contents_and_forwards_max_tokens(
    tmp_path: Path,
):
    target = tmp_path / "semver_util.py"
    target.write_text("def compare_semver(a, b):\n    return 1\n", encoding="utf-8")

    captured: dict = {}

    async def fake_execute(req, routing):
        captured["payload"] = req.payload
        captured["parameters"] = req.parameters
        res = MagicMock()
        res.output = {
            "structured_output": {
                "file_edits": [
                    {"path": "semver_util.py", "content": "def compare_semver(a, b):\n    return -1\n"}
                ]
            }
        }
        return res

    adapter = AIInfrastructureAdapter(
        router=MagicMock(),
        model_executor=MagicMock(),
        allow_deterministic_fallback=False,
    )
    adapter._execute_request = fake_execute  # type: ignore[method-assign]

    ctx = ExecutionContext(
        task_id="t1",
        task_name="Core Implementation",
        workspace_root=tmp_path,
        effective_model_requirements={"max_tokens": 2048},
        file_contents={"semver_util.py": target.read_text(encoding="utf-8")},
        last_evaluation=EvaluationResult(
            status=EvaluationStatus.FAILED,
            failures=["Test suite failure: 2 failed, 0 errors"],
            test_results=TestResultSummary(
                total_tests=7,
                passed_tests=5,
                failed_tests=2,
                error_tests=0,
                skipped_tests=0,
                failure_details=["FAILED test_semver_util.py::test_compare_prerelease_chain"],
                raw_summary_line="2 failed, 5 passed in 0.01s",
            ),
        ),
    )
    diag = DiagnosisReport(
        root_cause="Inverted prerelease comparison",
        failure_mechanism="AssertionError: assert 1 == -1",
        affected_files=["semver_util.py"],
        suggested_fix="Swap -1 and 1",
        confidence_score=0.95,
    )

    edits = await adapter.generate_repair(ctx, diag)

    assert len(edits) == 1
    assert edits[0]["path"] == "semver_util.py"
    assert captured["parameters"]["max_tokens"] == 2048
    prompt_text = captured["payload"]["prompt"]
    assert "Inverted prerelease comparison" in prompt_text
    assert "test_compare_prerelease_chain" in prompt_text
    assert "def compare_semver(a, b):" in prompt_text


@pytest.mark.asyncio
async def test_generate_repair_reports_truthful_detail_on_unparsed_output(
    tmp_path: Path,
):
    async def fake_execute(req, routing):
        res = MagicMock()
        res.output = {
            "finish_reason": "length",
            "output_tokens": 4096,
            "content": '{"file_edits": [{"path": "semver_util.py", "content": "def f():',
        }
        return res

    adapter = AIInfrastructureAdapter(
        router=MagicMock(),
        model_executor=MagicMock(),
        allow_deterministic_fallback=False,
    )
    adapter._execute_request = fake_execute  # type: ignore[method-assign]

    ctx = ExecutionContext(
        task_id="t2",
        task_name="Core Implementation",
        workspace_root=tmp_path,
    )
    diag = DiagnosisReport(
        root_cause="bad",
        failure_mechanism="AssertionError",
        affected_files=["semver_util.py"],
        suggested_fix="fix it",
        confidence_score=0.9,
    )

    with pytest.raises(RuntimeError) as exc_info:
        await adapter.generate_repair(ctx, diag)

    msg = str(exc_info.value)
    assert "no valid file_edits extracted" in msg
    assert "finish_reason='length'" in msg
    assert "output_tokens=4096" in msg

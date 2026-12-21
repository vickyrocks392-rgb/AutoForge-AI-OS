"""Regression tests for Phase 1 diagnostic evidence preservation.

Validates behaviour of:
- ``autoforge_execution.evaluation.parse_test_output`` / ``extract_pytest_failure_details``
- ``autoforge_execution.diagnosis.extract_failure_excerpt`` / ``FailureDiagnoser``
- ``autoforge_execution.ai_adapter.AIInfrastructureAdapter.generate_repair``
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from autoforge_execution.ai_adapter import AIInfrastructureAdapter
from autoforge_execution.context import ExecutionContext
from autoforge_execution.diagnosis import FailureDiagnoser, extract_failure_excerpt
from autoforge_execution.evaluation import EvaluationEngine, parse_test_output
from autoforge_execution.models import (
    CommandResult,
    DiagnosisReport,
    EvaluationResult,
    EvaluationStatus,
    LoopIterationRecord,
    TestResultSummary,
)


def _make_large_pytest_typeerror_output(padding_lines: int = 120) -> str:
    """Build realistic >6000 char pytest output with TypeError near the end."""
    dots = "." * 72 + " [ 66%]\n" + "." * 32 + "FF.F [100%]\n"
    filler = "\n".join(
        f"    # verbose fixture context line {i}: " + ("x" * 60)
        for i in range(padding_lines)
    )
    return (
        f"{dots}"
        "=================================== FAILURES ===================================\n"
        "________ TestSortVersions.test_sort_mixed_stable_prerelease_and_numeric ________\n"
        f"{filler}\n"
        "    def sort_versions(versions: list[str]) -> list[str]:\n"
        ">       return sorted(versions_copy, key=lambda v: parse_version(v))\n"
        "               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^\n"
        "E       TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'\n"
        "\n"
        "semver_util.py:213: TypeError\n"
        "=========================== short test summary info ============================\n"
        "FAILED test_semver_util.py::TestSortVersions::test_sort_mixed_stable_prerelease_and_numeric\n"
        "FAILED test_semver_util.py::TestSortVersions::test_sort_does_not_mutate_input\n"
        "FAILED test_semver_util.py::TestSortVersions::test_sort_preserves_build_metadata_strings\n"
        "3 failed, 105 passed in 0.04s\n"
    )


class _CapturingAIProvider:
    def __init__(self, diagnosis: DiagnosisReport | None = None) -> None:
        self.last_evidence: dict[str, Any] | None = None
        self._diagnosis = diagnosis or DiagnosisReport(
            root_cause="SemVer missing __lt__ caused TypeError in sorted()",
            failure_mechanism="TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'",
            affected_files=["semver_util.py"],
            suggested_fix="Implement __lt__ on SemVer or use cmp_to_key(compare_versions)",
            confidence_score=0.95,
        )

    async def generate_plan(self, context: ExecutionContext) -> str:
        return "plan"

    async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
        return []

    async def diagnose_failure(
        self, context: ExecutionContext, failure_evidence: dict[str, Any]
    ) -> DiagnosisReport:
        self.last_evidence = failure_evidence
        return self._diagnosis

    async def generate_repair(
        self, context: ExecutionContext, diagnosis: DiagnosisReport
    ) -> list[dict[str, Any]]:
        return []


def test_large_pytest_output_preserves_typeerror_in_excerpt() -> None:
    stdout = _make_large_pytest_typeerror_output(padding_lines=140)
    assert len(stdout) > 8000

    excerpt, truncated = extract_failure_excerpt(stdout, max_chars=4000)

    assert truncated is True
    assert "TRUNCATED:" in excerpt
    assert "TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'" in excerpt
    assert "semver_util.py:213: TypeError" in excerpt
    assert "FAILED test_semver_util.py::TestSortVersions::test_sort_mixed_stable_prerelease_and_numeric" in excerpt
    assert "3 failed, 105 passed in 0.04s" in excerpt


@pytest.mark.parametrize(
    "exc_line",
    [
        "TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'",
        "ValueError: invalid literal for int() with base 10: 'abc'",
        "AttributeError: 'SemVer' object has no attribute 'foo'",
        "KeyError: 'version'",
        "IndexError: list index out of range",
        "AssertionError: assert -1 == 1",
        "ImportError: cannot import name 'foo' from 'bar'",
        "ModuleNotFoundError: No module named 'missing_pkg'",
        "RuntimeError: unexpected state",
        "SyntaxError: invalid syntax",
    ],
)
def test_parse_test_output_extracts_all_standard_exceptions(exc_line: str) -> None:
    stdout = (
        "=================================== FAILURES ===================================\n"
        "E       " + exc_line + "\n"
        "=========================== short test summary info ============================\n"
        "FAILED test_mod.py::test_case\n"
        "1 failed, 2 passed in 0.03s\n"
    )
    summary = parse_test_output(stdout, "")
    assert summary.failed_tests == 1
    assert summary.passed_tests == 2
    assert "FAILED test_mod.py::test_case" in summary.failed_test_ids
    assert exc_line in summary.exception_summary
    assert exc_line in summary.failure_details


def test_parse_test_output_does_not_misclassify_unrelated_prose() -> None:
    stdout = (
        "This comment mentions TypeError and ValueError in prose only.\n"
        "FAILED test_mod.py::test_real\n"
        "1 failed in 0.01s\n"
    )
    summary = parse_test_output(stdout, "")
    assert summary.exception_summary == []
    assert summary.failed_test_ids == ["FAILED test_mod.py::test_real"]


@pytest.mark.asyncio
async def test_diagnoser_receives_exception_exit_code_source_and_prior_attempts(tmp_path: Path) -> None:
    src = tmp_path / "semver_util.py"
    src.write_text("class SemVer:\n    pass\n", encoding="utf-8")

    stdout = _make_large_pytest_typeerror_output(padding_lines=140)
    cmd_res = CommandResult(
        command=["python", "-m", "pytest", "test_semver_util.py", "-q"],
        exit_code=1,
        stdout=stdout,
        stderr="minor warning on stderr",
        duration_seconds=0.05,
    )
    eval_res = EvaluationEngine().evaluate_attempt([cmd_res])

    prior = LoopIterationRecord(
        iteration=1,
        action_plan="initial",
        changed_files=["semver_util.py"],
        commands_executed=[cmd_res],
        evaluation=eval_res,
        diagnosis=DiagnosisReport(root_cause="prior guess", confidence_score=0.4),
        passed=False,
    )
    ctx = ExecutionContext(
        task_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        task_name="Core Implementation",
        workspace_root=tmp_path,
        project_files=["semver_util.py"],
        file_contents={"semver_util.py": src.read_text(encoding="utf-8")},
        prior_iterations=[prior],
    )

    ai = _CapturingAIProvider()
    diagnoser = FailureDiagnoser(ai)
    report = await diagnoser.diagnose(ctx, eval_res, [cmd_res])

    ev = ai.last_evidence
    assert ev is not None
    assert ev["exit_code"] == 1
    assert ev["stdout_truncated"] is True
    assert ev["stdout_original_chars"] == len(stdout.strip())
    assert any("TypeError" in e for e in ev["exceptions"])
    assert any("test_sort_mixed_stable_prerelease_and_numeric" in t for t in ev["failed_tests"])
    assert "TypeError" in ev["stdout"]
    assert "minor warning on stderr" in ev["stderr"]
    assert "semver_util.py" in ev["source_context"]
    assert len(ev["prior_attempts"]) == 1
    assert report.confidence_score == 0.95


@pytest.mark.asyncio
async def test_diagnoser_caps_confidence_when_model_ignores_captured_exception(tmp_path: Path) -> None:
    stdout = _make_large_pytest_typeerror_output(padding_lines=10)
    cmd_res = CommandResult(
        command=["pytest", "-q"],
        exit_code=1,
        stdout=stdout,
        stderr="",
        duration_seconds=0.04,
    )
    eval_res = EvaluationEngine().evaluate_attempt([cmd_res])
    ctx = ExecutionContext(
        task_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        task_name="Core Implementation",
        workspace_root=tmp_path,
    )

    wrong_diag = DiagnosisReport(
        root_cause="Incorrect prerelease precedence ordering logic",
        failure_mechanism="Alphanumeric identifiers sorted before numeric ones",
        affected_files=["semver_util.py"],
        suggested_fix="Reorder prerelease comparison",
        confidence_score=0.95,
    )
    report = await FailureDiagnoser(_CapturingAIProvider(wrong_diag)).diagnose(ctx, eval_res, [cmd_res])

    assert report.confidence_score <= 0.45
    assert "TypeError" in report.failure_mechanism
    assert "confidence capped" in report.failure_mechanism


@pytest.mark.asyncio
async def test_generate_repair_prompt_includes_exception_source_command_and_history(tmp_path: Path) -> None:
    captured_payloads: list[dict[str, Any]] = []

    class _DummyRouter:
        pass

    class _DummyResult:
        def __init__(self) -> None:
            self.output = {
                "file_edits": [{"path": "semver_util.py", "content": "# fixed\n"}]
            }

    class _DummyExecutor:
        async def execute(self, req: Any, routing: Any) -> Any:
            captured_payloads.append(req.payload)
            return _DummyResult()

    adapter = AIInfrastructureAdapter(
        router=_DummyRouter(),  # type: ignore[arg-type]
        model_executor=_DummyExecutor(),
        allow_deterministic_fallback=False,
    )

    src_content = "class SemVer:\n    pass\n"
    (tmp_path / "semver_util.py").write_text(src_content, encoding="utf-8")

    cmd_res = CommandResult(
        command=[".venv/bin/python", "-m", "pytest", "test_semver_util.py", "-q"],
        exit_code=1,
        stdout=_make_large_pytest_typeerror_output(padding_lines=5),
        stderr="",
        duration_seconds=0.04,
    )
    eval_res = EvaluationResult(
        status=EvaluationStatus.FAILED,
        test_results=TestResultSummary(
            total_tests=108,
            passed_tests=105,
            failed_tests=3,
            failed_test_ids=["FAILED test_semver_util.py::TestSortVersions::test_sort_does_not_mutate_input"],
            exception_summary=["TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'"],
            failure_details=["TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'"],
            raw_summary_line="3 failed, 105 passed in 0.04s",
        ),
        execution_results=[cmd_res],
        failures=["Test suite failure: 3 failed, 0 errors"],
    )
    prior = LoopIterationRecord(
        iteration=1,
        changed_files=["semver_util.py"],
        evaluation=eval_res,
        diagnosis=DiagnosisReport(root_cause="Missing __lt__"),
        passed=False,
    )
    ctx = ExecutionContext(
        task_id=uuid.uuid4(),
        workflow_id=uuid.uuid4(),
        task_name="Core Implementation",
        workspace_root=tmp_path,
        project_files=["semver_util.py"],
        file_contents={"semver_util.py": src_content},
        input_data={"verification_commands": [[".venv/bin/python", "-m", "pytest", "test_semver_util.py", "-q"]]},
        last_evaluation=eval_res,
        prior_iterations=[prior],
    )
    diag = DiagnosisReport(
        root_cause="Missing __lt__ on SemVer",
        failure_mechanism="TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'",
        affected_files=["semver_util.py"],
        suggested_fix="Implement __lt__",
        confidence_score=0.95,
    )

    edits = await adapter.generate_repair(ctx, diag)
    assert edits == [{"path": "semver_util.py", "content": "# fixed\n"}]
    assert len(captured_payloads) == 1
    prompt = captured_payloads[0]["prompt"]
    assert "TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'" in prompt
    assert "class SemVer:" in prompt
    assert ".venv/bin/python -m pytest test_semver_util.py -q" in prompt
    assert "Prior Repair Attempts:" in prompt
    assert "Do NOT modify test files or test expectations" in prompt

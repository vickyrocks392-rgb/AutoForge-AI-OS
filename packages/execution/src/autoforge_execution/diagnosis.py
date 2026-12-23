"""
Failure Diagnosis — analyzes failed attempts to guide reimplementation.

Captures failure evidence (stderr, stdout failure excerpts, exit codes,
structured exception summaries, failed test identifiers, source context,
and prior repair history) and produces an evidence-grounded DiagnosisReport
via AI Infrastructure reasoning.
"""

from __future__ import annotations

import re
from typing import Any

from autoforge_execution.ai_adapter import AIEngineeringProvider
from autoforge_execution.context import ExecutionContext
from autoforge_execution.evaluation import extract_pytest_failure_details
from autoforge_execution.models import (
    CommandResult,
    DiagnosisConfidenceStatus,
    DiagnosisReport,
    EvaluationResult,
)

_MAX_STDOUT_EXCERPT_CHARS = 4000
_MAX_STDERR_EXCERPT_CHARS = 2000
_MAX_SOURCE_FILE_CHARS = 6000
_MAX_SOURCE_FILES = 5

_EXC_TYPE_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception))\b")


def extract_failure_excerpt(stdout: str, max_chars: int = _MAX_STDOUT_EXCERPT_CHARS) -> tuple[str, bool]:
    """Extract the highest-signal failure sections from test stdout.

    Preserves short test summary info, ``FAILED``/``ERROR`` node IDs,
    exception lines (``E   TypeError: ...``), ``file.py:line: Exception``
    references, failing call-site lines (``> ...``), and the final tail
    instead of blindly slicing from offset 0.

    Returns ``(excerpt, was_truncated)``.
    """
    text = stdout.strip()
    if not text:
        return "", False
    if len(text) <= max_chars:
        return text, False

    lines = text.splitlines()

    # 1. Capture short test summary info + final timing line
    summary_lines: list[str] = []
    in_summary = False
    for line in lines:
        if "short test summary info" in line:
            in_summary = True
            summary_lines.append(line)
            continue
        if in_summary:
            summary_lines.append(line)
    if not summary_lines and lines:
        summary_lines = lines[-15:]

    # 2. Capture high-signal traceback lines (failing call-site, exception, file:line)
    signal_lines: list[str] = []
    seen_signal: set[str] = set()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if (
            stripped.startswith("> ")
            or stripped.startswith("E ")
            or stripped.startswith("FAILED ")
            or stripped.startswith("ERROR ")
            or re.match(r"^[^\s:]+\.py:\d+:", stripped)
            or stripped.startswith("___") and "___" in stripped[3:]
        ):
            # Include one line of preceding context for 'E   ...' when concise
            if stripped.startswith("E ") and i > 0:
                prev = lines[i - 1]
                if prev.strip().startswith(">") and prev not in seen_signal:
                    signal_lines.append(prev)
                    seen_signal.add(prev)
            if line not in seen_signal:
                signal_lines.append(line)
                seen_signal.add(line)

    # Assemble prioritised excerpt within budget
    parts: list[str] = []
    header = f"[TRUNCATED: original stdout {len(text)} chars; showing extracted failure evidence]\n"
    remaining = max_chars - len(header)

    summary_block = "=== SHORT TEST SUMMARY & TAIL ===\n" + "\n".join(summary_lines)
    if len(summary_block) > remaining // 2:
        summary_block = summary_block[-(remaining // 2):]
    remaining -= len(summary_block) + 2

    if signal_lines and remaining > 200:
        signal_header = "=== EXTRACTED TRACEBACK & EXCEPTION LINES ===\n"
        budget = remaining - len(signal_header)
        kept: list[str] = []
        used = 0
        for sline in signal_lines:
            cost = len(sline) + 1
            if used + cost > budget:
                break
            kept.append(sline)
            used += cost
        if kept:
            parts.append(signal_header + "\n".join(kept))

    parts.append(summary_block)
    excerpt = header + "\n\n".join(parts)
    if len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars]
    return excerpt, True


def _extract_tail(text: str, max_chars: int) -> tuple[str, bool]:
    stripped = text.strip()
    if len(stripped) <= max_chars:
        return stripped, False
    marker = f"[TRUNCATED: original {len(stripped)} chars; showing tail]\n"
    return marker + stripped[-(max_chars - len(marker)):], True


def _ground_diagnosis_confidence(
    report: DiagnosisReport,
    exceptions: list[str],
) -> DiagnosisReport:
    """Backward-compatible wrapper around evaluate_diagnosis_against_evidence."""
    return evaluate_diagnosis_against_evidence(report, {"exceptions": exceptions})


def evaluate_diagnosis_against_evidence(
    report: DiagnosisReport,
    evidence: dict[str, Any],
) -> DiagnosisReport:
    """
    Compare a model-produced DiagnosisReport against captured execution evidence.
    Assigns an explicit machine-readable DiagnosisConfidenceStatus, reasons,
    evidence references, and repair_blocked flag. Never treats self-reported
    confidence_score as proof of correctness.
    """
    exceptions: list[str] = list(evidence.get("exceptions") or [])
    failed_tests: list[str] = list(evidence.get("failed_tests") or [])
    stdout: str = str(evidence.get("stdout") or "")
    stderr: str = str(evidence.get("stderr") or "")
    failures: list[str] = list(evidence.get("failures") or [])
    failed_commands: list[dict[str, Any]] = list(evidence.get("failed_commands") or [])
    known_files: set[str] = set(evidence.get("changed_files") or []) | set((evidence.get("source_context") or {}).keys())
    prior_attempts: list[dict[str, Any]] = list(evidence.get("prior_attempts") or [])
    exit_code = evidence.get("exit_code")

    reasons: list[str] = []
    refs: list[str] = []
    contradicted = False
    partial = False

    has_any_evidence = bool(exceptions or failed_tests or stdout.strip() or stderr.strip() or failures or failed_commands)
    if not has_any_evidence:
        return report.model_copy(
            update={
                "confidence_status": DiagnosisConfidenceStatus.INSUFFICIENT_EVIDENCE,
                "confidence_reasons": ["No captured exceptions, failed tests, or command output in evidence."],
                "evidence_references": [],
                "confidence_score": min(report.confidence_score, 0.3),
                "repair_blocked": True,
            }
        )

    combined_diag = f"{report.root_cause}\n{report.failure_mechanism}\n{report.suggested_fix}"
    diag_lower = combined_diag.lower()

    # 1. Contradiction: failure observed, but diagnosis claims success / no error
    failure_observed = bool(failed_tests or exceptions or failed_commands or (isinstance(exit_code, int) and exit_code != 0))
    if failure_observed and any(p in diag_lower for p in ("all tests pass", "no failure", "no error", "succeeded without")):
        contradicted = True
        reasons.append("Diagnosis claims success/no-error despite captured failure evidence.")
        refs.append(f"exit_code={exit_code}")

    # 2. Exception grounding: captured exception types must not be ignored
    exc_types: list[str] = []
    for exc in exceptions:
        m = _EXC_TYPE_RE.search(exc)
        if m and m.group(1) not in exc_types:
            exc_types.append(m.group(1))
    if exc_types:
        refs.extend(f"exception:{et}" for et in exc_types[:5])
        if not any(et in combined_diag for et in exc_types):
            partial = True
            reasons.append(f"Captured exception(s) {exc_types[:5]} were not referenced by the diagnosis.")

    # 3. Source location grounding: affected_files must exist in known files or tracebacks
    combined_output = f"{stdout}\n{stderr}"
    if report.affected_files:
        unseen_files = [
            f for f in report.affected_files
            if f not in known_files and f not in combined_output
        ]
        if unseen_files:
            contradicted = True
            reasons.append(f"Diagnosis references source location(s) not present in evidence: {unseen_files}.")
        else:
            refs.extend(f"file:{f}" for f in report.affected_files[:5])

    # 4. Failed test references
    if failed_tests:
        refs.extend(f"test:{t}" for t in failed_tests[:5])

    # 5. Repeated rejected proposal check
    norm_fix = re.sub(r"\s+", " ", (report.suggested_fix or "").strip().lower())
    norm_rc = re.sub(r"\s+", " ", (report.root_cause or "").strip().lower())
    for prev in prior_attempts:
        prev_rc = re.sub(r"\s+", " ", str(prev.get("prior_root_cause") or "").strip().lower())
        if not prev.get("passed") and prev_rc and prev_rc == norm_rc and norm_fix:
            # Same root cause repeated after a failed attempt
            partial = True
            reasons.append(f"Root cause repeats prior failed iteration {prev.get('iteration')}.")
            break

    if contradicted:
        status = DiagnosisConfidenceStatus.CONTRADICTED
        capped_score = min(report.confidence_score, 0.25)
        blocked = True
        note = f"[Evidence grounding note: {'; '.join(reasons)}; confidence capped.]"
    elif partial:
        status = DiagnosisConfidenceStatus.PARTIALLY_SUPPORTED
        capped_score = min(report.confidence_score, 0.45)
        blocked = False
        note = f"[Evidence grounding note: {'; '.join(reasons)}; confidence capped.]"
    else:
        status = DiagnosisConfidenceStatus.SUPPORTED
        capped_score = report.confidence_score
        blocked = False
        reasons.append("Diagnosis aligns with captured failure evidence.")
        note = ""

    updated_mechanism = (
        f"{report.failure_mechanism}\n{note}".strip()
        if note
        else report.failure_mechanism
    )
    return report.model_copy(
        update={
            "failure_mechanism": updated_mechanism,
            "confidence_score": capped_score,
            "confidence_status": status,
            "confidence_reasons": reasons,
            "evidence_references": refs,
            "repair_blocked": blocked,
        }
    )


def check_repair_proposal_safety(
    proposed_edits: list[dict[str, Any]],
    prior_file_snapshots: list[dict[str, str]],
    diagnosis: DiagnosisReport | None = None,
) -> tuple[bool, str]:
    """
    Safeguard before applying a repair attempt:
    - Blocks if diagnosis is CONTRADICTED, INSUFFICIENT_EVIDENCE, or repair_blocked=True.
    - Detects repeated/substantially unchanged proposals compared to prior attempts.
    Returns (is_safe, reason).
    """
    if diagnosis is not None:
        if diagnosis.repair_blocked or diagnosis.confidence_status in (
            DiagnosisConfidenceStatus.CONTRADICTED,
            DiagnosisConfidenceStatus.INSUFFICIENT_EVIDENCE,
        ):
            return False, (
                f"Repair blocked due to diagnosis status {diagnosis.confidence_status.value}: "
                + "; ".join(diagnosis.confidence_reasons)
            )

    if not proposed_edits:
        return False, "Repair proposal contains no file edits."

    proposed_map = {
        str(e.get("path")): str(e.get("content", ""))
        for e in proposed_edits
        if e.get("path")
    }
    if not proposed_map:
        return False, "Repair proposal has no valid target paths."

    for idx, prev_map in enumerate(prior_file_snapshots):
        if prev_map and all(prev_map.get(p) == content for p, content in proposed_map.items()):
            return False, f"Repair proposal is identical to prior failed attempt #{idx + 1}."

    return True, "Repair proposal passed safety checks."


class FailureDiagnoser:
    """
    Diagnoses failure mechanism and root cause from execution evidence.
    """

    def __init__(self, ai_provider: AIEngineeringProvider) -> None:
        self._ai = ai_provider

    async def diagnose(
        self,
        context: ExecutionContext,
        evaluation: EvaluationResult,
        command_results: list[CommandResult],
    ) -> DiagnosisReport:
        """
        Assemble structured failure evidence and run diagnostic reasoning.
        """
        raw_stderr = "\n---\n".join(c.stderr.strip() for c in command_results if c.stderr.strip())
        raw_stdout = "\n---\n".join(c.stdout.strip() for c in command_results if c.stdout.strip())

        stdout_excerpt, stdout_truncated = extract_failure_excerpt(
            raw_stdout, max_chars=_MAX_STDOUT_EXCERPT_CHARS
        )
        stderr_excerpt, stderr_truncated = _extract_tail(
            raw_stderr, max_chars=_MAX_STDERR_EXCERPT_CHARS
        )

        # Structured failed test IDs and exception summary (combine parser output
        # with direct extraction so nothing is lost even if test_results is None).
        failed_tests: list[str] = []
        exceptions: list[str] = []
        if evaluation.test_results is not None:
            failed_tests.extend(evaluation.test_results.failed_test_ids or [])
            exceptions.extend(evaluation.test_results.exception_summary or [])
        if raw_stdout or raw_stderr:
            parsed_ids, parsed_excs, _ = extract_pytest_failure_details(
                f"{raw_stdout}\n{raw_stderr}"
            )
            for item in parsed_ids:
                if item not in failed_tests:
                    failed_tests.append(item)
            for item in parsed_excs:
                if item not in exceptions:
                    exceptions.append(item)

        failed_commands = [
            {"argv": c.command, "exit_code": c.exit_code, "timed_out": c.timed_out}
            for c in command_results
            if c.exit_code != 0 or c.timed_out
        ]
        exit_codes = [c.exit_code for c in command_results]

        # Attach bounded current source contents for project files
        source_context: dict[str, str] = {}
        for rel_path in list(context.project_files or [])[:_MAX_SOURCE_FILES]:
            content = (context.file_contents or {}).get(rel_path)
            if content is None:
                candidate = context.workspace_root / rel_path
                try:
                    if candidate.is_file():
                        content = candidate.read_text(encoding="utf-8")
                except OSError:
                    content = None
            if content is not None:
                source_context[rel_path] = content[:_MAX_SOURCE_FILE_CHARS]

        # Compact prior iteration history so diagnosis avoids repeating dead ends
        prior_attempts: list[dict[str, Any]] = []
        for rec in (context.prior_iterations or [])[-5:]:
            summary_line = ""
            if rec.evaluation and rec.evaluation.test_results:
                summary_line = rec.evaluation.test_results.raw_summary_line
            prior_attempts.append(
                {
                    "iteration": rec.iteration,
                    "passed": rec.passed,
                    "changed_files": list(rec.changed_files or []),
                    "test_summary": summary_line,
                    "prior_root_cause": rec.diagnosis.root_cause if rec.diagnosis else None,
                }
            )

        evidence: dict[str, Any] = {
            "status": evaluation.status.value,
            "exit_code": exit_codes[0] if len(exit_codes) == 1 else exit_codes,
            "failures": evaluation.failures,
            "recommendations": evaluation.recommendations,
            "failed_tests": failed_tests[:40],
            "exceptions": exceptions[:20],
            "test_summary": evaluation.test_results.model_dump() if evaluation.test_results else None,
            "stderr": stderr_excerpt,
            "stderr_truncated": stderr_truncated,
            "stdout": stdout_excerpt,
            "stdout_truncated": stdout_truncated,
            "stdout_original_chars": len(raw_stdout),
            "failed_commands": failed_commands,
            "changed_files": context.project_files,
            "source_context": source_context,
            "prior_attempts": prior_attempts,
        }

        report = await self._ai.diagnose_failure(context, evidence)
        return evaluate_diagnosis_against_evidence(report, evidence)

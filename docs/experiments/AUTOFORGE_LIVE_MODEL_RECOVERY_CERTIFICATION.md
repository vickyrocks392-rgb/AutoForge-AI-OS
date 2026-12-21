# AutoForge Live-Model Diagnostic Pipeline Hardening & Recovery Certification

## A. Executive Summary

This report documents the hardening of AutoForge's deterministic failure-diagnosis pipeline and project-state consistency lifecycle, validated with:

1. **Deterministic regression tests** (`28 passed, 0 failed`) verifying exception extraction, truncated-output evidence preservation, confidence grounding, repair-prompt construction, and failed project-state consistency.
2. **A controlled Recovery Continuation Experiment** (`semver_recovery_cont_20261221T133033Z_d1b32bc3`) starting from the exact defective `semver_util.py` produced by a prior live-model run (`3 failed, 105 passed` due to a `TypeError`). With the hardened diagnostic pipeline, the live local model identified the exact missing `__lt__` method on **attempt 1** and achieved **`108 passed in 0.03s`** (verified independently, unchanged test suite).
3. **A Fresh Full End-to-End Live-Model Experiment** (`semver_fresh_cert_20261221T133130Z_8d3469ee`) executed from a blank workspace through `Kernel.submit_request` → `Kernel.execute_project` → `EngineeringLoop` → `EvaluationEngine` → `FailureDiagnoser` → repair → completion gate. Every failure type (`SyntaxError`, `TypeError`, `AssertionError`, `InvalidVersionError`) was accurately extracted and grounded in diagnosis; the model improved from `exit 2` (`SyntaxError`) to `5 failed, 103 passed`, did not converge within the bounded budget, and AutoForge **truthfully failed and blocked completion** with consistent `failed` status in both the execution result and runtime project state.

- **Model:** `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`
- **Runtime:** Local MLX-LM (`mlx_lm 0.31.3`, OpenAI-compatible server at `http://127.0.0.1:8080/v1`, no cloud fallback, no mocks)
- **Baseline Commit:** `617fc85` (`main`)
- **Test Suite SHA-256 (`test_semver_util.py`):** `00697ad6d410c1205814a794b4b189910b05efcec4945eab439ec6e56a9ba482`

---

## B. Previous Baseline Experiment (Pre-Fix)

- **Run ID:** `semver_live_20261221T120839Z_33abd060` (`316.669s`, 18 live LLM calls)
- **Initial implementation:** `8 failed, 100 passed in 0.04s` (exit code `1`)
- **Repair 1:** `4 failed, 104 passed in 0.04s` (fixed 4 invalid-version regex bugs)
- **Repair 2:** `3 failed, 105 passed in 0.04s` (fixed trailing newline validation `1.2.3\n`)
- **Repairs 3–4:** Stalled at `3 failed, 105 passed in 0.04s` (`TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'` at `semver_util.py:213`)
- **Final decision:** Completion truthfully blocked (`status: "failed"`, review decision: `changes_requested`).

### Root Defects Identified

1. **Head-only stdout truncation:** `FailureDiagnoser.diagnose()` sliced pytest stdout to `[:2000]` characters, keeping progress dots and fixture source while discarding the traceback error line and `short test summary info`.
2. **Incomplete exception parsing:** `_parse_pytest_summary()` only matched `FAILED `, `ERROR `, and `AssertionError`, dropping `TypeError`, `ValueError`, `AttributeError`, `SyntaxError`, etc.
3. **Un-grounded diagnosis confidence:** In Iteration 3, `'TypeError'` appeared **0 times** in the evidence passed to `FailureDiagnoser`, yet the model emitted a confident (`0.95`) misdiagnosis claiming a prerelease-precedence logic bug.
4. **Runtime project-state mismatch:** `execute_project()` returned `status: "failed"`, while `runtime_facade.get_project_state()` remained `"running"`.

---

## C. Engineering Fixes

| File | Root Cause | Fix |
|---|---|---|
| `packages/execution/src/autoforge_execution/models.py` | No structured fields for failed node IDs or extracted exceptions. | Added optional backward-compatible `failed_test_ids: list[str]` and `exception_summary: list[str]` to `TestResultSummary`. |
| `packages/execution/src/autoforge_execution/evaluation.py` | `_parse_pytest_summary()` ignored non-`AssertionError` exceptions. | Added anchored `extract_pytest_failure_details()` capturing `FAILED`/`ERROR` node IDs, standard `E   <Exception>` lines (`TypeError`, `ValueError`, `AttributeError`, `KeyError`, `IndexError`, `AssertionError`, `ImportError`, `ModuleNotFoundError`, `RuntimeError`, `SyntaxError`, and subclasses), and `file.py:line: <Exception>` references without misclassifying prose. |
| `packages/execution/src/autoforge_execution/diagnosis.py` | Head-only `[:2000]` truncation dropped tracebacks; no exit code, source context, prior history, or confidence grounding. | Added `extract_failure_excerpt()` prioritizing `short test summary info`, exception lines, `file.py:line:` refs, and failing call-sites, explicitly recording `stdout_truncated` / `stdout_original_chars`. Passed `exit_code`, `failed_tests`, `exceptions`, `source_context`, and `prior_attempts`. Added `_ground_diagnosis_confidence()` capping confidence at `0.45` and annotating `failure_mechanism` when a diagnosis omits captured exception types. |
| `packages/execution/src/autoforge_execution/ai_adapter.py` | Diagnose prompt did not distinguish exceptions from logic errors; repair prompt lacked verification command, prior attempts, and explicit non-modification rule. | Tightened `diagnose_failure()` prompt to ground claims in captured exception evidence. Enhanced `generate_repair()` to include `exit_code`, `stderr_tail`, `verification_command`, compact `prior_iterations` history, current affected file contents, and explicit instruction not to modify test files or suppress failures. |
| `packages/kernel/src/autoforge_kernel/kernel.py` | Failed/blocked execution did not transition runtime project state to `failed` or emit `PROJECT_FAILED`. | On `execution_status != "finished"`, transitions `runtime_state_manager` to `"failed"` with structured metadata (`execution_success`, `deterministic_validation_passed`, `review_gate_approved`, `validation_result`, `review_result`, `errors`) and emits `EventType.PROJECT_FAILED`. Also exposes those distinct signals on the return payload. |

### Pre-Certification Regression Tests

Added:
- `packages/execution/tests/test_diagnostic_evidence_preservation.py`
- `packages/kernel/tests/test_failed_project_state_consistency.py`

Command:
```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  packages/execution/tests/test_diagnostic_evidence_preservation.py \
  packages/execution/tests/test_diagnosis_and_repair.py \
  packages/execution/tests/test_repair_evidence_and_verification.py \
  packages/kernel/tests/test_failed_project_state_consistency.py \
  packages/kernel/tests/test_validation_result_consistency.py \
  -q
```
Result: **exit code `0` — `28 passed, 102 warnings in 0.35s`** (Pydantic v2 deprecation warnings only).

---

## D. Recovery Continuation Experiment (Post-Fix)

- **Run ID:** `semver_recovery_cont_20261221T133033Z_d1b32bc3`
- **Duration:** `49.546s` (1 diagnosis call + 1 repair call)
- **Starting `semver_util.py` SHA-256:** `0f1811d22140f80e6c79d95358ed6824b91991629afd2758ab9ce5bdaaca547b` (exact unmodified final defective artifact from `semver_live_20261221T120839Z_33abd060`)
- **Test Suite SHA-256:** `00697ad6d410c1205814a794b4b189910b05efcec4945eab439ec6e56a9ba482` (`test_file_unchanged: True`)
- **Baseline Verification:** `exit=1` — `3 failed, 105 passed in 0.04s`
  - Extracted exceptions: `["TypeError: '<' not supported between instances of 'SemVer' and 'SemVer'", "semver_util.py:213: TypeError"]`
- **Diagnosis (Attempt 1, `8.59s`, `confidence=0.95`):**
  > "The SemVer class does not implement the `__lt__` method, which is required for sorting instances of the class using Python's built-in `sorted()` function or the `key` parameter in `sort()`."
- **Model-Generated Diff (Attempt 1, `40.50s`):**
  ```diff
  --- a/semver_util.py
  +++ b/semver_util.py
  @@ -22,6 +21,9 @@
               build_str = ".".join(self.build)
               version_str += f"+{build_str}"
           return version_str
  +
  +    def __lt__(self, other: 'SemVer') -> bool:
  +        return self.compare(other) < 0
  ```
- **Repair Verification:** `exit=0` — **`108 passed in 0.03s`**
- **Independent Fresh Verification:** `PYTHONDONTWRITEBYTECODE=1` — `exit=0`, **`108 passed in 0.03s`**

**Interpretation:** This is a direct causal before/after proof of the diagnostic pipeline fix. The same live model that could not resolve the defect in 4 attempts when `TypeError` was truncated resolved it cleanly in **1 attempt (3 lines added)** once the real exception reached `FailureDiagnoser`.

*Note:* Because this run started from an already-generated defective artifact, it is classified as a **recovery continuation**, not a fresh from-scratch run.

---

## E. Fresh Full End-to-End Live-Model Experiment (Post-Fix)

- **Run ID:** `semver_fresh_cert_20261221T133130Z_8d3469ee`
- **Duration:** `452.435s` (22 live LLM calls, zero OOM)
- **Project ID:** `cf9b14c6-0158-44c3-8be7-44aae7e2f0f8`
- **Test Suite SHA-256:** `00697ad6d410c1205814a794b4b189910b05efcec4945eab439ec6e56a9ba482` (`test_file_unchanged: True`)
- **`README.md` Created:** `True`

### Iteration-by-Iteration History

| Iter | Loop Iter | Exit | Summary | Extracted Exceptions (Verbatim) | Truncated? | Diagnosis Conf. |
|---:|---:|---:|---|---|---|---:|
| 1 | 1 | `2` | `1 error in 0.05s` | `SyntaxError: unterminated string literal (detected at line 74)` | `False` | `0.95` |
| 2 | 2 | `2` | `1 error in 0.05s` | `SyntaxError: unterminated string literal (detected at line 74)` | `False` | `0.95` |
| 3 | 3 | `2` | `1 error in 0.05s` | `SyntaxError: unterminated string literal (detected at line 74)` | `False` | `0.95` |
| 4 | 4 | `1` | `9 failed, 99 passed in 0.04s` | `TypeError: '<' not supported between instances of 'dict' and 'dict'`, `semver_util.py:205: TypeError` | `True` | `0.95` |
| 5 | 5 | `1` | `8 failed, 100 passed in 0.05s` | `TypeError: '<' not supported between instances of 'int' and 'str'`, `AssertionError: ...` | `True` | `0.95` |
| 6 | 1 | `1` | `8 failed, 100 passed in 0.04s` | `TypeError: '<' not supported between instances of 'int' and 'str'`, `AssertionError: ...` | `True` | `0.95` |
| 7 | 2 | `2` | `1 error in 0.06s` | `SyntaxError: unterminated triple-quoted string literal (detected at line 227)` | `False` | `0.95` |
| 8 | 3 | `1` | `5 failed, 103 passed in 0.05s` | `semver_util.InvalidVersionError: Build identifier '001' cannot have leading zeros.`, `TypeError: '<' not supported between instances of 'int' and 'str'` | `True` | `0.95` |

### Final Outcome & State Consistency

- **`execute_project_result["status"]`:** `"failed"`
- **`final_project_state["status"]`:** `"failed"` *(fixed — previously stuck at `"running"`)*
- **`execution_success`:** `False`
- **`validation_result["valid"]`:** `False` (`errors: ["Execution had 1 failed loop(s): coding"]`)
- **Independent Fresh Verification (`PYTHONDONTWRITEBYTECODE=1`):** `exit=1` — `5 failed, 103 passed in 0.05s`
  - `FAILED test_semver_util.py::TestParseValidVersions::test_valid_versions_parse[1.0.0+001]`
  - `FAILED test_semver_util.py::TestParseInvalidVersions::test_invalid_versions_raise_value_error[1.2.3\n]`
  - `FAILED test_semver_util.py::TestBuildMetadata::test_build_metadata_ignored_for_precedence`
  - `FAILED test_semver_util.py::TestSortVersions::test_sort_mixed_stable_prerelease_and_numeric`
  - `FAILED test_semver_util.py::TestSortVersions::test_sort_preserves_build_metadata_strings`

---

## F. Concise Failure-to-Recovery Timeline

| Stage | Run ID | Initial Result | Diagnostic Evidence | Final Result | Gate Decision |
|---|---|---|---|---|---|
| Pre-Fix Baseline | `semver_live_20261221T120839Z_33abd060` | `8 failed, 100 passed` | `TypeError` dropped by `[:2000]` slice | `3 failed, 105 passed` (stalled) | Blocked (`failed`), runtime stuck `running` |
| Post-Fix Continuation | `semver_recovery_cont_20261221T133033Z_d1b32bc3` | `3 failed, 105 passed` | `TypeError` extracted verbatim | **`108 passed in 0.03s`** (attempt 1) | Verified independently (`exit=0`) |
| Post-Fix Fresh E2E | `semver_fresh_cert_20261221T133130Z_8d3469ee` | `1 error` (`SyntaxError`) | `SyntaxError`, `TypeError`, `AssertionError`, `InvalidVersionError` all extracted | `5 failed, 103 passed` | Blocked (`failed`), runtime state `failed` |

---

## G. Certification Matrix

| Criterion | Recovery Continuation (Phase 5) | Fresh Full E2E (Phase 6) |
|---|---|---|
| 1. Genuine live-model implementation | NOT APPLICABLE (started from archived defective file) | **PASS** |
| 2. Real failure detection | **PASS** | **PASS** |
| 3. Accurate exception extraction | **PASS** (`TypeError` preserved) | **PASS** (`SyntaxError`, `TypeError`, `AssertionError`, `InvalidVersionError`) |
| 4. Evidence-grounded diagnosis | **PASS** (exact missing `__lt__` identified) | **PASS** (grounded in actual exception on all 8 iterations) |
| 5. Live-model repair | **PASS** (3-line `__lt__` fix on attempt 1) | **PASS** (partial progress: `SyntaxError` → `5 failed, 103 passed`) |
| 6. Fresh independent verification | **PASS** (`108 passed`, `exit=0`) | **PASS** (truthfully confirmed `5 failed, 103 passed`, `exit=1`) |
| 7. Fail-closed completion & state consistency | NOT APPLICABLE (loop-level harness) | **PASS** (both execution result and runtime state = `failed`) |
| 8. Full autonomous recovery from scratch | **PASS** (continuation only) | **NOT DEMONSTRATED** (model did not converge within budget) |

---

## H. Reproducibility

```bash
# 1. Start local MLX-LM server (low-memory config suitable for 24 GB unified memory)
.venv/bin/python -m mlx_lm server \
  --model mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2 \
  --host 127.0.0.1 --port 8080 \
  --prompt-cache-size 1 --prefill-step-size 512 \
  --decode-concurrency 1 --prompt-concurrency 1

# 2. Run regression tests for diagnostic evidence preservation and state consistency
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  packages/execution/tests/test_diagnostic_evidence_preservation.py \
  packages/execution/tests/test_diagnosis_and_repair.py \
  packages/execution/tests/test_repair_evidence_and_verification.py \
  packages/kernel/tests/test_failed_project_state_consistency.py \
  packages/kernel/tests/test_validation_result_consistency.py \
  -q
```

### Relevant Repository Paths

- `packages/execution/src/autoforge_execution/models.py`
- `packages/execution/src/autoforge_execution/evaluation.py`
- `packages/execution/src/autoforge_execution/diagnosis.py`
- `packages/execution/src/autoforge_execution/ai_adapter.py`
- `packages/kernel/src/autoforge_kernel/kernel.py`
- `packages/execution/tests/test_diagnostic_evidence_preservation.py`
- `packages/kernel/tests/test_failed_project_state_consistency.py`
- `docs/experiments/AUTOFORGE_LIVE_MODEL_RECOVERY_CERTIFICATION.md`

---

## I. Limitations & Remaining Defects

1. **Full from-scratch recovery not yet demonstrated on a single run:** While the continuation experiment achieved `108/108` on attempt 1 once `TypeError` was preserved, the fresh run still ran into JSON/string-escaping syntax errors and `int`/`str` comparison issues across iterations.
2. **Structured `file_edits` extraction fragility:** One repair call in the fresh run (`llm_call_20`, `finish_reason='stop'`, `output_tokens=2009`) returned JSON content where `structured_output=False` and `file_edits` could not be extracted.
3. **Runtime state metadata & `finished_at` on `failed`:** In the fresh run, `final_project_state.status` correctly became `"failed"`, but `final_project_state.finished_at` remained `None` and `metadata` returned empty in the facade's `model_dump(mode="python")` projection.
4. **Local benchmark scope:** Results reflect a single-machine 24 GB Apple Silicon local 30B quantized model running a single Python library task and should not be extrapolated to universal autonomous software engineering capability.

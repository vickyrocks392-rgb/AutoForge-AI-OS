# 18-LF — VALIDATION GOVERNANCE AUDIT

**Gate:** 18LF-post-certification-audit
**Type:** READ-ONLY
**Date:** 2026-09-30
**Audited commit:** `f5d0741c3ab1b1504bfaf59419c95c5af7df03e6`

---

## 1. Certified Layered Contract — Verified

| Layer | Implementation | Status |
|---|---|---|
| 1. Requester-declared verification | `resolve_verification_command()` reads `verification_command` / `verify_command` / `test_command` from durable config | ✅ |
| 2. Engine-declared verification | `verification_scorecard` carried on `RoutedExecution`, published as a durable artifact | ✅ |
| 3. Deterministic validation | `WorkspaceValidationPort.validate_project()` | ✅ |
| 4. Validation evidence | Projected into review context via `_validation_review_context()` | ✅ |
| 5. Review | `KernelReviewEngineAdapter` → unmodified `ConcreteReviewEngine` | ✅ |
| 6. Completion | `finalize_project()` enforces both gates | ✅ |

### 1.1 Autonomous Verification Discovery — NOT introduced ✅

Confirmed absent. The port reads **only** what the requester declared. No heuristics,
no language inference, no auto-generated test command. When nothing is declared it
returns `{"required": False, "performed": False}` — never a fabricated pass.

*(Note: the modernization/migration spec builders do apply **defaults** for their own
engine parameters — e.g. `source_languages or ["python"]`. These are **engine input
specifications**, not verification commands, and create no verification contract.)*

---

## 2. Lifecycle Components Verified

| Component | Verified |
|---|---|
| `verification_commands` lifecycle | ✅ `_with_verification_commands()` injects declared argv into `input_data["verification_commands"]` — the shape `WorkforceWorker.execute_task` already reads. Input is **copied, never mutated**. |
| `WorkspaceEnvironment` | ✅ Reused unchanged; no new runner introduced |
| `parse_test_output` | ✅ Reused unchanged (see **Finding F-01** — defect is *in* this pre-existing parser) |
| Verification scorecard | ✅ Engine-produced, transported on `RoutedExecution` |
| Validation evidence | ✅ `output`/`error_output` truncated to last 4000 chars; structured `test_results` |
| Final review evidence | ✅ `FinalReviewEvidenceCollector` reads real `DurableArtifactCatalog` records |
| Completion enforcement | ✅ Enforced **after** the review gate, independently |

---

## 3. D-8 SAFETY INVARIANTS — CASES A–E

Source of truth: `completion.py:684-709` (enforcement) and `test_d8_safety_matrix.py`
(executable proof). **All five tests executed and PASSED.**

| Case | Condition | Required outcome | Result |
|---|---|---|---|
| **A** | verification exists + tests pass | completion allowed | ✅ PASS |
| **B** | verification exists + tests fail | completion **blocked** | ✅ PASS |
| **C** | mandatory verification missing | not silently passing | ✅ PASS (`required=False, performed=False` — distinguishable from a pass) |
| **D** | Review **APPROVED** + validation **FAILED** | completion **blocked** | ✅ PASS |
| **E** | Review **REJECTED** + validation **PASSED** | completion **blocked** | ✅ PASS |

### 3.1 The Central Invariant Holds

```
DETERMINISTIC VALIDATION FAILURE  cannot be overridden by  LLM REVIEW APPROVED
```

**Verified in source** (`completion.py:694-709`): the deterministic check is evaluated
**independently and after** `review_gate["approved"]`. A failed validation returns
`"success": False` with `"overridden_by": "deterministic_validation_gate"` — naming both
the review verdict and the validation truth so the override is auditable.

### 3.2 Independent End-to-End Confirmation (real pytest output)

Executed read-only against the real `WorkspaceValidationPort` with genuine
`python -m pytest -q tests` runs (not synthesised strings):

| Scenario | exit_code | `passed` | Gate blocks? |

---

## 4. Additional Governance Guarantees Verified

| Guarantee | Status | Evidence |
|---|---|---|
| Review APPROVED alone is insufficient | ✅ | Deterministic gate is a separate, later check |
| Review rejection blocks completion | ✅ | CASE E |
| Empty evidence cannot vacuously approve | ✅ | `DEF-18LR-B1`: `_has_evidence_authority() and not evidence_files` → `approved=False` |
| Final review receives real durable evidence | ✅ | `FinalReviewEvidenceCollector` reads 18-K catalog; **no synthetic `manifest.json` placeholder remains** |
| Review Engine semantics unmodified | ✅ | `packages/review/` — **0 changes**; 114 tests pass |
| Validation is not LLM-judged | ✅ | Port executes a command and parses a runner; no model call |
| Validation exception fails closed | ✅ | `_collect_validation_evidence` returns `passed: False` on exception rather than `None` |
| Review exception fails closed | ✅ | Caught and reported as `approved=False` (closes 18-L's silent-pass class) |

---

## 5. FINDING F-01 — Test-count reporting defect (MEDIUM, non-blocking)

**Component:** `packages/execution/src/autoforge_execution/evaluation.py`
→ `parse_test_output()` (pre-existing; **not modified by 18-L**)

**Defect.** The pytest branch requires the `=== ... in X.XXs ===` wrapper:

```python
re.search(r"===+\s*([^\n=]+in\s+[\d\.]+s)\s*===+", combined)
```

Real `pytest -q` output has **no** such wrapper. Independently reproduced:

| Input | Parsed result |
|---|---|
| Real `pytest -q` → `"..\n2 passed in 0.00s\n"` | `total=0, passed=0` ❌ |
| `"=== 3 passed in 0.01s ==="` | `total=3, passed=3` ✅ |
| `"1 failed, 4 passed in 0.02s"` (no wrapper) | `total=0` ❌ |

**Consequence.** `test_results` counts are zero for real pytest runs. Visible in the
committed evidence: `18LE-canonical-integration/evidence/greenfield.json` →
`"reason": "Verification command passed (0 tests)."`, `total_tests: 0`,
`raw_summary_line: ""`.

**Impact on the safety gate: NONE.** `passed` is computed from
`result.exit_code != 0` (`validation_wiring.py:179,189`), **not** from parsed counts.
Independently confirmed in §3.2. **D-8 is not bypassable through this defect.**

**Actual impact — reporting fidelity only:**
1. The Review Engine receives all-zero counts instead of real numbers — weakening
   *evidence quality*, not the gate.
2. `has_test_failures` derives from parsed counts so stays `False`; but
   `validation_passed=False` still reaches the review context correctly.
3. The report narrative (§5 "STDOUT '.. 2 passed'") is **more accurate than** the
   machine-readable `test_results` block in the same evidence file.

**Severity: MEDIUM.** Evidence/audit fidelity. Does not affect completion safety.

**Test-fidelity gap (related):** `test_d8_safety_matrix.py` uses synthetic
`=== ... ===` strings rather than real pytest output, so the existing suite does not
detect this. Not a safety gap.

**Recommended next action (NOT performed):** extend `parse_test_output` to accept the
unwrapped `N passed, M failed in X.XXs` form, and change the D-8 matrix fixtures to run
real pytest. Assign to a follow-up gate.

---

## 6. Verdict

**VALIDATION GOVERNANCE: SOUND**

The D-8 invariant — deterministic validation failure cannot be overridden by LLM review
approval — **holds under real-world execution**, not merely under the certified test
fixtures. The only defect found (F-01) degrades reported test *counts* and does not
weaken the gate.

|---|---|---|---|
| Real suite, **1 failing test** | 1 | `False` | **YES — blocked (safe)** |
| Real suite, all passing | 0 | `True` | no — proceeds |

**The safety property is confirmed with real runner output.**

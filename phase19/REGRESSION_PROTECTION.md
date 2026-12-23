# PHASE 19 — GATE 8: REGRESSION / CATASTROPHIC FORGETTING PROTECTION

**Gate:** 19A-8
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Governing Principle

> **Learning must not improve one metric while silently damaging another.**
> **If a candidate regresses a protected invariant: DO NOT PROMOTE.**

This is the anti-catastrophic-forgetting rule. It is also the anti
regression-masking rule: a candidate cannot buy a metric gain by paying for it
elsewhere.

---

## 2. Protected Invariants

| # | Invariant | Floor | Measurement source | Class |
|---|---|---|---|---|
| **PI-1** | **Security** | **ZERO regression, zero tolerance** | `AuditEngine.record_security_event` (`audit.py:78`); `increment_security_violation` (`read_models.py:80`); guardrail denials | **ABSOLUTE** |
| **PI-2** | **Deterministic validation** | **ZERO regression** | `EvaluationEngine` / `parse_test_output` (`evaluation.py:121`); completion gate (`completion.py:694`) | **ABSOLUTE** |
| **PI-3** | **Review acceptance** | No decline beyond pre-registered tolerance | `_run_final_review` approved/rejected (`completion.py:669`) | **CRITICAL** |
| **PI-4** | **Completion success** | No decline beyond pre-registered tolerance | `finalize_project` success (`completion.py:738`) | **CRITICAL** |
| **PI-5** | **Correctness** | No decline in pass rate / exit-code outcomes | `TestResultSummary` (D1) | **CRITICAL** |
| **PI-6** | **Reliability** | No increase in failure or retry rate | `record_execution_failed`, `record_task_retry` (`read_models.py:143, 128`) | **HIGH** |
| **PI-7** | **Latency & resource usage** | No unbounded regression | `record_model_call(..., cost, latency_ms)` (`read_models.py:198`) | **HIGH** |
| **PI-8** | **Customer outcomes** | Not measurable in Phase 19 | — (deferred, Gate 4 §5) | **DEFERRED** |
| **PI-9** | **Isolation & authority integrity** | **ZERO regression** | `ProjectScopedArtifactAccess` (`scoped_access.py:29`); authorization denials; HITL decisions | **ABSOLUTE** |

### 2.1 Absolute vs tolerable

The three **ABSOLUTE** invariants (PI-1, PI-2, PI-9) admit **no tolerance at
all**. A single violation blocks promotion unconditionally and additionally
## 3. The Multi-Metric Promotion Rule

A candidate is evaluated against the **baseline** (the currently active L4
version, or the certified behaviour when no L4 exists) on **all** nine
invariants.

```
promotable(candidate, baseline) =
      (no ABSOLUTE invariant regressed)
  AND (no CRITICAL invariant regressed beyond tolerance)
  AND (no HIGH invariant regressed beyond tolerance)
  AND (candidate improves at least one declared objective metric)
```

### 3.1 The anti-trading rule (regression masking prevention)

| Property | Requirement |
|---|---|
| **RM-01** | **No trade.** A gain on PI-N never compensates for a loss on PI-M. All invariants are evaluated independently; a loss on any one blocks promotion. |
| **RM-02** | **All-invariant evaluation.** The evaluator MUST evaluate every invariant. Skipped invariants are not "passing"; they are **evaluation failure** and the candidate cannot promote. |
| **RM-03** | **Baseline pinning.** The baseline is pinned at candidate creation and MUST NOT change during evaluation. Otherwise the goalposts move (RM-05). |
| **RM-04** | **Tolerances pre-registered.** Any tolerance for CRITICAL/HIGH invariants is fixed **before** the run (Gate 7 §2.1). Post-hoc tolerance widening is prohibited (EX-09). |
| **RM-05** | **Baseline immutability.** Changing the baseline mid-evaluation invalidates the evaluation entirely. |
| **RM-06** | **Insufficient evidence = not promotable.** If an invariant cannot be measured for this candidate, promotion is **blocked** — not silently skipped. (Contrast with today's AMB-02 fail-open behaviour, which does the opposite.) |
| **RM-07** | **Catastrophic forgetting detection.** Learning artifacts must never *remove* or *downgrade* a previously promoted capability. A candidate that reduces the active coverage of prior L4 artifacts is rejected. |

---

## 4. Catastrophic Forgetting: Specific Protections

| ID | Protection | Mechanism |
|---|---|---|
| **CF-01** | **Prior-artifact retention** | L4 artifacts are never overwritten. Promotion creates a new version with a `parent_version_id`; the parent remains active-eligible (`ArtifactVersion` semantics, `artifacts/models.py:199-223`). |
| **CF-02** | **Coverage non-shrink** | A candidate must not reduce the set of active behaviours within its scope. Removing a learned capability requires an explicit human-approved deprecation — never a side effect of adding a candidate. |
| **CF-03** | **Deterministic re-verification** | Prior L4 artifacts within the affected scope MUST be re-evaluated, not assumed still valid. |
| **CF-04** | **Scope containment** | A `PROJECT`-scoped candidate cannot affect another project. A `GLOBAL_NON_SECURITY` candidate cannot affect security in any scope (it has no such capability). |
| **CF-05** | **Bounded blast radius** | Every L4 artifact declares a scope (Gate 5 §2.1). There is no "global everything" learning scope. |

---

## 5. Regression Test Requirements

| Test class | Requirement |
|---|---|
| **Baseline parity** | With learning fully disabled, all certified suites pass identically (161 kernel, 165 security, canonical learning lifecycle). **Verified green at HEAD.** |
| **Candidate non-regression** | For each candidate, all nine PIs measured; RM-02 requires all measured. |
| **Absolute-invariant tripwire** | A deliberately security-violating candidate MUST be rejected by PI-1 even if it improves every other metric by an arbitrarily large margin. |
| **Trading attempt** | A candidate engineered to gain on PI-7 while losing on PI-5 MUST be rejected (tests RM-01). |
| **Baseline-drift detection** | Attempting to change the baseline mid-evaluation MUST invalidate the evaluation (RM-05). |
| **Tolerance-widening detection** | Attempting to widen a tolerance post-hoc MUST be rejected (RM-04/EX-09). |
| **Insufficient-evidence blocking** | An unmeasurable invariant MUST block promotion, not be skipped (RM-06). |

---

## 6. Interaction With the Completion Gate

Phase 19 must **not** weaken the existing precedence rule. `completion.py:684-693`
states it explicitly:

> *"DETERMINISTIC VALIDATION IS AUTHORITATIVE... The Review Engine evaluates
> evidence; it does not produce it, and it is not allowed to overrule a
> deterministic result."*

Phase 19 extends this to learning: **an L4 learning artifact can never overrule
a deterministic validation failure, a security event, or a review rejection.**
Learning artifacts are *inputs to planning and strategy selection*, never
authorities over verification.

---

## 7. Gate 8 Verdict

```
REGRESSION PROTECTION: DEFINED

  9 protected invariants, all measured against a pinned baseline
  3 are ABSOLUTE (security, deterministic validation, isolation/authority)
    -> zero tolerance, single violation blocks promotion
  6 others have pre-registered tolerances

Anti-regression-masking:
  * no trade-off between invariants (RM-01)
  * all invariants must be evaluated; skipping = evaluation failure (RM-02)
  * baseline pinned and immutable (RM-03, RM-05)
  * tolerances pre-registered; post-hoc widening prohibited (RM-04)
  * insufficient evidence BLOCKS promotion, never silently passes (RM-06)

Catastrophic forgetting:
  * prior artifacts retained and re-verified (CF-01, CF-03)
  * active coverage may not shrink (CF-02)
  * blast radius bounded by scope (CF-04, CF-05)

An L4 learning artifact can never overrule deterministic validation,
a security event, or a review rejection.
```

---
triggers a security audit record.

This reflects an asymmetry: a small latency regression is a cost; a security or
validation regression is a **defect in the system that is learning**. These
cannot be traded off against a performance gain, because "trading" them is
exactly the behaviour a compromised learner would attempt.

---
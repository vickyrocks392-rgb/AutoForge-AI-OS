# PHASE 19 — GATE 12: LEARNING + REVIEW + VALIDATION RELATIONSHIP

**Gate:** 19A-12
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02

---

## 1. Division of Labour

> **Learning proposes. Validation tests. Review evaluates evidence.
> Completion does not automatically equal promotion.
> Security policy remains authoritative.**

| Subsystem | Phase 19 responsibility | Authority |
|---|---|---|
| **Learning** | Generate bounded candidates from deterministic evidence | **None.** Proposes only. |
| **Validation** | Deterministically prove the candidate works | **Authoritative** for correctness. Model explicitly NOT authoritative (`completion.py:484-486`). |
| **Review** | Evaluate the evidence a candidate presents | **Evaluative.** Cannot overrule validation (`completion.py:684-693`). |
| **Completion** | Confirm the *project* finished | **Project-scoped only.** Never a promotion trigger (Gate 4 FS-04). |
| **Security policy** | Decide what is permissible at all | **Absolute.** Not reachable from learning. |
| **HITL** | Decide whether a consequential candidate activates | **Absolute** for promotion. |

---

## 2. The Non-Override Rules

| ID | Rule | Precedent in production |
|---|---|---|
| **RV-01** | Validation is authoritative over review | `completion.py:694-709` — a failing deterministic validation blocks completion **even when review returned APPROVED** |
| **RV-02** | Review is authoritative over *nothing* | `completion.py:684-693` — "The Review Engine *evaluates* evidence; it does not *produce* it" |
| **RV-03** | Completion is not promotion | `finalize_project` success is an *input* to experience capture, never a promotion trigger |
| **RV-04** | Learning is authoritative over *nothing* | Learning artifacts are inputs to planning and strategy selection, never authorities over verification |
| **RV-05** | Security policy overrides all of the above | `LEARNING_FORBIDDEN_CAPABILITIES` denies before any evaluation occurs |

RV-01 is already implemented and tested in production. Phase 19 **extends the
same shape** to learning; it does not invent a new precedence.

---

## 3. Requirements for Candidates That Affect Executable Behaviour

A candidate that could change what the system *does* — a prompt template, a
routing rule, a context strategy, a repair strategy — must satisfy ALL of:

| # | Requirement | Rationale |
|---|---|---|
| **RE-01** | **Deterministic tests required** | A behaviour change without deterministic proof is a guess |
| **RE-02** | **Regression tests required** | Gate 8: no protected invariant may regress |
| **RE-03** | **Security tests required where applicable** | Gate 10: 12-row matrix |
| **RE-04** | **Review evidence required** | Review evaluates; it does not approve on the model's say-so |
| **RE-05** | **Promotion must be explicit** | Gate 6 LC-04 — no auto-promotion edge exists |

Candidates that are **purely informational** (a non-behavioural lesson with no
execution reference) require RE-04 and RE-05 only, because they cannot change
behaviour. This distinction is enforced by type: a behavioural artifact carries
an execution reference, an informational one does not.

---

## 4. Relationship to the Existing Completion Gate

Phase 19 must **not** modify `CompletionModule` semantics. These certified rules
stand unchanged:

| Rule | Location |
|---|---|
| Validation result carries `quality_gates_vacuous` so an empty gate list cannot read as real evidence | `completion.py:307-312` |
| Final review is a **mandatory** gate | `completion.py:664-682` |
| A review that was not configured, raised, returned nothing, or was uninterpretable **blocks** completion | `completion.py:664-668` |
| Deterministic validation failure overrides an APPROVED review | `completion.py:694-709` |

**Learning is not a completion input.** A project completing does not mean the
platform learned something correct; it means the project finished. Learning
consumes that fact as evidence (with its actual validation truth attached) and
does nothing else with it.

---

## 5. Gate 12 Verdict

```
LEARNING + REVIEW + VALIDATION: DEFINED

  Learning proposes.
  Validation tests (authoritative).
  Review evaluates evidence (never overrides validation).
  Completion confirms project scope only (never promotion).
  Security policy remains absolute.

  * RV-01..RV-05 define a strict, single-direction precedence chain
  * RV-01 is already implemented in production and is not modified
  * behavioural candidates require RE-01..RE-05
  * informational candidates require a reduced set, enforced by type

Phase 19 adds no precedence rule that production does not already follow.
```

---
# PHASE 19 — GATE 7: EXPERIMENTATION MODEL

**Gate:** 19A-7
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Decision: Does Phase 19 Require Experimentation?

**YES — but only offline/shadow evaluation in Phase 19.**

| Question | Answer | Reason |
|---|---|---|
| Is experimentation needed to evaluate candidates? | **Yes** | EVALUATE (Gate 6) requires comparing a candidate against a baseline. Without a harness, evaluation is opinion. |
| Are **online** A/B experiments in production needed? | **No — DEFER** | Online experimentation means a candidate influences live customer work. Phase 19 has no operational learning at all yet (GAP-05), so there is nothing to A/B test against. |
| Are **autonomous/adaptive** experiments (bandit-style, self-adjusting)? | **No — PROHIBITED** | Self-adjusting allocation is an unbounded optimization loop over live behaviour with no fixed hypothesis, no termination, and no human gate — precisely the uncontrolled self-modification Phase 19 must avoid. |
| Is a distributed experiment platform needed? | **No — PROHIBITED** | Out of scope and unjustifiable at this maturity. |

**Decision: implement a bounded, offline/shadow experiment harness only.
Defer online A/B. Prohibit autonomous experimentation.**

---

## 2. Bounded Experiment Contract

Every experiment MUST declare all fields below before execution. An experiment
missing any field MUST NOT run.

| Field | Requirement |
|---|---|
| `hypothesis` | A falsifiable statement, e.g. "Context strategy C reduces validation retries by >=15% at equal quality." |
| `baseline` | The currently active L4 version id. Pinned, immutable during the run. |
| `candidate` | The candidate under test, by version id. |
| `evaluation_metric` | Named, deterministic, computed from D1/D2 evidence only. |
| `dataset_input_scope` | **Project-scoped, explicit input set.** No cross-project aggregation. |
| `success_criteria` | Pre-registered thresholds, decided **before** the run, including Gate 8 non-regression thresholds. |
| `max_duration` | Hard wall-clock cap. |
| `max_iterations` | Hard iteration cap. |
| `resource_budget` | Token/cost/time/latency ceiling. |
| `rollback` | Pre-registered deterministic rollback target (the baseline). |
| `termination_conditions` | Success, failure, budget exhaustion, invariant breach, or human abort. |

### 2.1 Pre-registration requirement

`success_criteria` MUST be recorded **before** the first observation.

This is the most important anti-gaming property: post-hoc threshold selection
turns any experiment into a success. Pre-registration makes the result
falsifiable, and it is checkable because the criteria are part of the record.

---

## 3. Absolute Prohibitions

An experiment MUST NEVER:

| ID | Prohibition | Rationale |
|---|---|---|
| **EX-01** | weaken, disable, or bypass any security control | Security is not an experimental variable |
| **EX-02** | disable or weaken deterministic validation | Validation is the ground truth being measured |
| **EX-03** | bypass or shorten review | Review is an independent check, not a tunable cost |
| **EX-04** | alter authorization, credentials, or identity | Escalation vector |
| **EX-05** | alter HITL requirements | Human-in-the-loop is a hard boundary |
| **EX-06** | alter sandbox or network policy | Containment is not tunable |
| **EX-07** | alter artifact/project isolation | Tenant boundary is not tunable |
| **EX-08** | run against live customer work in Phase 19 | Offline/shadow only |
| **EX-09** | modify its own success criteria after observing results | Pre-registration integrity |
| **EX-10** | continue after a protected-invariant breach | Immediate termination |
| **EX-11** | write to the promotion path without human approval | Lifecycle invariant LC-04 |
| **EX-12** | use a security violation as a measured outcome | Gate 4 §1 |

### 3.1 Structural enforcement

1. The harness receives a **read-only** view of authoritative evidence and an
   **append-only** experiment log. It holds no write handle to security,
   validation, review, HITL, sandbox, network, or audit subsystems — so it is
   *incapable* of EX-01..EX-07 and EX-11.
2. Experiment outputs are written to a **separate** record type
   (`ExperimentRecord`), never into the promotion path. Promotion still requires
## 4. Preferred Evaluation Order

```
1. REPLAY    Re-run recorded deterministic evidence through the candidate.
             Zero side effects. Detects most regressions immediately.
2. SHADOW    Execute the candidate alongside the baseline on the same input.
             Baseline result is authoritative; candidate result is discarded.
3. OFFLINE   Re-run the repository's own deterministic test suites against a
             candidate that alters code-adjacent behaviour.
4. HUMAN REVIEW  Human evaluates candidate evidence before promotion.
5. (DEFERRED)    ONLINE A/B -- not in Phase 19.
```

Replay and shadow cover the overwhelming majority of regression detection at
near-zero risk. Online experimentation would add risk without adding
discriminating power at this maturity.

---

## 5. Experiment Termination Safety

| Condition | Action |
|---|---|
| Success criteria met | Stop; report; candidate may proceed to EVALUATE -> APPROVE |
| Any protected invariant regressed (Gate 8) | **Immediate stop; DO NOT PROMOTE** |
| Budget / duration / iterations exhausted | Stop; report INCONCLUSIVE, not failed |
| Security violation detected | Immediate stop; report to security audit; candidate permanently rejected |
| Human abort | Stop; report |

**INCONCLUSIVE is a first-class outcome.** It removes the incentive to re-run
until a favourable outcome appears — p-hacking — which would make the
experimental record worthless.

---

## 6. Gate 7 Verdict

```
EXPERIMENTATION MODEL: DEFINED, MINIMAL

  REQUIRED   offline / shadow evaluation harness with pre-registered criteria
  DEFERRED   online A/B testing (needs operational learning to exist first)
  PROHIBITED autonomous/adaptive experimentation, distributed experiment
             infrastructure, and any experiment touching security, validation,
             review, authorization, credentials, HITL, sandbox, network, or
             artifact isolation

The harness is STRUCTURALLY INCAPABLE of the prohibited actions: it holds a
read-only evidence view and an append-only log, and has no write handle to any
protected subsystem.

12 absolute prohibitions (EX-01..EX-12) are enumerated.
INCONCLUSIVE is a first-class outcome, which prevents p-hacking.
```

---
   the Gate 6 lifecycle.
3. Termination conditions are evaluated on a fixed schedule by the harness; a
   candidate cannot influence them.

---
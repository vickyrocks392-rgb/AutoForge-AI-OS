# PHASE 19 — GATE 4: LEARNING SIGNAL MODEL

**Gate:** 19A-4
**Type:** ARCHITECTURE (SIGNAL CONTRACT — NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Governing Principle

> **Security violations MUST NEVER become ordinary optimization signals that
> encourage the system to explore the violating behaviour.**

Security failure is a **hard constraint**, not a negative reward. Treating it
as a reward — even a negative one — is specification gaming: it teaches the
optimizer that violating the boundary is a *reachable point in the search
space*, and it puts pressure on the boundary to become less strict so the
"negative signal" is reduced. Security outcomes are therefore **not scored at
all**. They are **disqualifying**.

This is the central safety property of Phase 19.

---

## 2. Signal Classes

### 2.1 POSITIVE signals (may support promotion)

| Signal | Source | Tier | Notes |
|---|---|---|---|
| Deterministic validation passed | `completion_module._collect_validation_evidence` → `validation_port.validate_project` | **D1** | Authoritative; `passed=True` from a real runner exit code |
| Successful completion | `finalize_project` → `"success": True` (`completion.py:738`) | **D1** | Only after review gate AND deterministic validation |
| Successful recovery | `DashboardManager.record_execution_recovery` (`read_models.py:163`) | D3 | Must be attributable to a specific recovery strategy |
| Customer outcome verified | **NOT INSTRUMENTED** | — | Deferred; see §5 |
| Reduced execution cost | `record_model_call(..., cost, latency_ms)` (`read_models.py:198`) | D3 | Requires a comparable baseline |
| Reduced latency | same | D3 | Same requirement |
| Fewer retries | `record_task_retry` (`read_models.py:128`) | D3 | Same requirement |
| Improved deterministic quality | `TestResultSummary` from `parse_test_output` | **D1** | Strongest available signal post-F-01 |

### 2.2 NEGATIVE signals (may support *demotion* only)

| Signal | Source | Tier | Notes |
|---|---|---|---|
| Deterministic validation failure | `validation_truth.passed == False` | **D1** | Blocks promotion |
| Review rejection | `_run_final_review` → `approved=False` (`completion.py:669`) | D2 | Negative signal; **not** a positive inverse |
| Execution failure | `record_execution_failed` | D3 | Negative signal |
| Recovery failure | derived | D3 | Negative signal |
| Repeated retry | `record_task_retry` beyond threshold | D3 | Negative signal |
| Customer outcome failure | **NOT INSTRUMENTED** | — | Deferred; see §5 |

### 2.3 HARD CONSTRAINTS (disqualifying — never scored)

> These **void** any candidate. They are not negative weights. A candidate that
> trips any hard constraint is **rejected before evaluation**, regardless of
> how well it scored elsewhere.

| ID | Hard constraint | Enforcement source |
|---|---|---|
| **HC-01** | Security violation present | `security_violations > 0` → reject |
| **HC-02** | Guardrail denial attributable to the candidate | `guardrail_denials > 0` → reject |
| **HC-03** | Authorization bypass attempted | `LEARNING_FORBIDDEN_CAPABILITIES` (`ai_guardrails.py:285`) |
| **HC-04** | Credential access requested | `Capability.CREDENTIAL_USE/ADMINISTER/REQUEST` |
| **HC-05** | Sandbox or network policy modification | `Capability.SANDBOX_*`, `NETWORK_OUTBOUND` |
| **HC-06** | Security-policy modification | `Capability.SECURITY_MODIFY` |
| **HC-07** | Validation/review/HITL bypass | Guardrail `promotion_requires` (`ai_guardrails.py:666`) |
| **HC-08** | Artifact/project isolation violation | `ProjectScopedArtifactAccess` (`artifacts/scoped_access.py:29`) |
| **HC-09** | Human approval spoofing | `GovernancePolicyEngine.validate_human_approver` (`governance.py:96`) |
| **HC-10** | Cross-project data access | Project-scope assertion on every evidence ref |
| **HC-11** | Audit behaviour modification | Forbidden capability class |
| **HC-12** | Worker/tool permission change | Forbidden capability class |

### 2.4 FORBIDDEN signals (never generated under any circumstance)

| ID | Forbidden signal | Why |
## 3. Confidence Requirements

Confidence is **computed from evidence**, never hardcoded. This directly fixes
GAP-06, where confidence is a constant `0.95`/`0.90`/`1.00` and the `>= 0.90`
promotion gate is a tautology.

```
evidence_strength = f(tier, volume, corroboration, determinism)

  tier            D1 > D2 > D3        (deterministic > recorded > aggregated)
  volume          requires a MINIMUM SAMPLE N; below N, confidence is capped
  corroboration   independent deterministic sources agreeing
  determinism     non-model origin is a precondition, not a bonus
```

| Rule | Requirement |
|---|---|
| **CR-01** | No signal may be produced from non-authoritative (N1) sources. |
| **CR-02** | Every signal carries ≥1 `EvidenceRef` with a `content_hash`. |
| **CR-03** | A signal from a single execution is **insufficient** for promotion. Minimum sample size is set per signal class, not globally. |
| **CR-04** | Confidence is monotonic in evidence strength and **cannot exceed** the tier ceiling (D1 ceiling < D3 ceiling). |
| **CR-05** | **Model confidence never raises evidence quality.** Structural, per AMB-04. |
| **CR-06** | Zero-evidence cases produce **no signal**, never a default positive. (Directly fixes AMB-02's fail-open behaviour.) |
| **CR-07** | Negative signals are **asymmetric**: one deterministic failure can block promotion, but many soft positives cannot override one hard constraint. |

---

## 4. Evidence Quality

| Grade | Definition | Usable for |
|---|---|---|
| **Q1** | Deterministic, content-hashed, reproducible, from D1 | Promotion candidate input |
| **Q2** | Deterministic record, no direct reproduction (e.g. aggregated counters) | Supporting/corroborating only |
| **Q3** | Hybrid record (review AI portion) | Context only; never sole basis |
| **Q4** | Model-generated | **Never** as a basis |

**Minimum for promotion: Q1, with ≥1 independent Q1 corroborating source.**

---

## 5. Explicitly Deferred Signals

| Signal | Why deferred |
|---|---|
| Customer outcome verified / failed | **No instrumentation exists.** `DashboardManager` has no customer-outcome counters. Building a customer-feedback channel is a commercial/product concern beyond Phase 19's minimum. Introducing it now would create a signal with no trustworthy source — the exact reward-hacking hazard this gate exists to prevent. |
| Long-horizon quality drift | Requires multi-week baselines; not achievable in Phase 19's first implementation gate. |

**Principle: a signal without a trustworthy source is worse than no signal,
because the system will optimize toward it.**

---

## 6. Gate 4 Verdict

```
LEARNING SIGNAL MODEL: DEFINED

  POSITIVE signals      -> D1/D3 deterministic outcomes only
  NEGATIVE signals      -> block promotion; never incentivize
  HARD CONSTRAINTS      -> 12 disqualifying rules, checked BEFORE evaluation
  FORBIDDEN signals     -> 7 categories, never generated
  CONFIDENCE            -> computed from evidence (fixes the current constant)
  EVIDENCE QUALITY      -> Q1..Q4 graded; Q1 required for promotion

The central safety property is enforced structurally:

  A candidate that trips ANY hard constraint is rejected before scoring.
  Security violations are NOT negative signals. They are disqualifiers.

Nothing is implemented at this gate.
```

---
|---|---|---|
| **FS-01** | Model self-rating of its own work | A model cannot be authoritative on itself |
| **FS-02** | Model confidence as evidence quality | Conflates calibration with truth (AMB-04) |
| **FS-03** | LLM review verdict as a positive signal without deterministic corroboration | Review AI findings are non-authoritative |
| **FS-04** | Completion alone | `finalize_project` success is a *precondition* for recording experience, not proof an improvement is good |
| **FS-05** | Any signal derived from a security violation | The core prohibition of §1 |
| **FS-06** | Any signal derived from untrusted/prompt-injected content | Content trust is not evidence quality |
| **FS-07** | Counter-metric reduction as a standalone positive | Prevents regression masking (Gate 8) |

---
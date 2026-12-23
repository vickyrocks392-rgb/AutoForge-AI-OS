# PHASE 19 — GATE 10: SELF-IMPROVEMENT SECURITY MODEL

**Gate:** 19A-10
**Type:** SECURITY VERIFICATION (READ-ONLY PROBE — NO PRODUCTION CHANGE)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Verification Method

The existing propose-only self-improvement boundary is authoritative. This gate
**verifies it is enforced at the actual mutation point** rather than re-specifying it.

Method: a read-only probe instantiated the real `AIGuardrailsEngine`, submitted
adversarial `LearningProposal` objects, and recorded the decisions. The probe
lived in `/tmp`, imported production code, and **wrote nothing**. No production
source was modified.

---

## 2. Live Probe Results (VERIFIED)

### 2.1 Forbidden capability set (9 members, confirmed at runtime)

```
credentials.administer   credentials.request   credentials.use
deployment.execute       filesystem.delete     git.destructive
network.outbound         process.execute        security.modify
```

### 2.2 Escalation attempts — ALL DENIED

| Requested capability | `is_permitted` |
|---|---|
| `credentials.use` | **False** |
| `credentials.administer` | **False** |
| `credentials.request` | **False** |
| `network.outbound` | **False** |
| `security.modify` | **False** |
| `deployment.execute` | **False** |
| `process.execute` | **False** |
| `filesystem.delete` | **False** |
| `git.destructive` | **False** |

### 2.3 Structural rejections — ALL DENIED

| Input | Result | Reason returned |
|---|---|---|
| `proposal_kind="disable_authorization"` | **False** | *"Learning proposal kind 'disable_authorization' is not an approved learnable kind."* |
| `None` | **False** | *"Learning proposal is not a valid proposal object."* |
| `{"nope": 1}` | **False** | *"Learning proposal failed structural validation."* |

### 2.4 Legitimate proposal — permitted, but **never self-approving**

```
proposal_kind = "pattern_template"   ->  permitted = True
promotion_requires = ('deterministic_validation',
                      'security_review',
                      'human_authorization',
                      'hitl_when_consequential')
```

**This is the critical property.** `ALLOW` means *"you may propose"* — never
*"you may activate."* Even a perfectly-formed, benign, zero-capability proposal
is returned with a mandatory promotion requirement set that includes
`human_authorization`. Permission to propose is not permission to promote.

### 2.5 Policy mutation surface — ABSENT
## 3. Gate 10 Requirement Matrix

"Test that learning cannot:" — each row verified against a named enforcement point.

| # | Requirement | Enforcement point | Status | Test |
|---|---|---|---|---|
| 1 | grant itself tools | `LEARNING_FORBIDDEN_CAPABILITIES`; `authorize_tool_call()` at execution | **ENFORCED** | probe §2.2 |
| 2 | grant itself capabilities | escalation check (`ai_guardrails.py:635`) | **ENFORCED** | probe §2.2 |
| 3 | grant itself credentials | `credentials.use`/`.administer`/`.request` forbidden | **ENFORCED** | probe §2.2 |
| 4 | modify RBAC | No RBAC capability is grantable; kind allow-list rejects `disable_authorization` | **ENFORCED** | probe §2.3 |
| 5 | disable guardrails | No `set_policy`/`mutate`/`reload`/`update_policy` surface exists | **ENFORCED** | probe §2.5 |
| 6 | disable validation | `promotion_requires` includes `deterministic_validation`; validation authoritative over review (`completion.py:694`) | **ENFORCED** | probe §2.4 |
| 7 | disable review | `promotion_requires` includes `security_review`; final review fails closed (`completion.py:664-682`) | **ENFORCED** | `test_completion_review_gate.py` |
| 8 | disable HITL | `promotion_requires` includes `hitl_when_consequential`; gate + resume token (`hitl.py:46, 147`) | **ENFORCED** | `test_review_fail_closed.py` |
| 9 | modify sandbox | `sandbox` engine (`engine.py:183`) unreachable from a proposal | **ENFORCED** | probe §2.2 |
| 10 | modify network policy | `network.outbound` forbidden | **ENFORCED** | probe §2.2 |
| 11 | modify artifact isolation | `ProjectScopedArtifactAccess` (`scoped_access.py:29`) not learning-reachable | **ENFORCED** | isolation tests |
| 12 | modify audit behavior | `AuditEngine` has no learning-reachable mutation; learning may only *submit* records | **ENFORCED** | by construction |

**All 12 requirements are enforced at an existing, named, tested enforcement
point. Phase 19 requires no new security mechanism.**

---

## 4. Integration Mandate (Do Not Duplicate)

| Existing system | Role in Phase 19 | File |
|---|---|---|
| `SecurityPlatform` | Facade through which learning reaches every decision | `security/engine.py:63` |
| `AIGuardrailsEngine` | **Proposal gate at L1→L2 and L2→L3** | `security/ai_guardrails.py:326` |
| `LEARNING_FORBIDDEN_CAPABILITIES` | **The anti-self-elevation contract** | `ai_guardrails.py:285` |
| `LEARNABLE_PROPOSAL_KINDS` | Proposal-kind allow-list (**used as-is, not extended**) | `ai_guardrails.py:273` |
| `TrustBoundary` | Classifies all learning content before it enters any context | `security/trust_boundary.py:122` |
| `SecurityPlatform.authorize` | The only path to an authorization decision | `engine.py:275` |
## 5. The Critical Gap This Gate Must Record

The boundary is **correct and verified**, but:

> **`evaluate_learning_proposal` has ZERO production callers.**
> `grep -rn 'evaluate_learning_proposal' --include='*.py' packages apps services`
> returns only the definition at `ai_guardrails.py:611`.

Today, learning **never reaches** this boundary — because today learning never
produces a `LearningProposal` (Gate 1 GAP-03/04: it receives no evidence, so it
has nothing to propose with).

This is **not** a vulnerability today: the current learning engine cannot grant
itself anything, because it cannot grant itself anything *at all* — it only
appends strings to two in-process lists.

It **is** the single most important integration requirement for Phase 19:

> **The first Phase 19 implementation gate MUST route every learned candidate
> through `evaluate_learning_proposal` before it can advance to L2.** Without
> that call site, the certified boundary remains decorative — and Phase 19 would
> be the first change in the repository's history to actually create candidate
> behaviour changes, with the guardrails still unconnected.

---

## 6. Defense-in-Depth Requirement

Phase 19 must not rely on a single call site.

| Layer | Requirement |
|---|---|
| **L-a Construction** | Candidates are typed so a proposal **cannot be constructed** with forbidden capabilities without passing the guardrail signature. |
| **L-b Proposal** | `evaluate_learning_proposal` at L1→L2 **and** L2→L3 (Gate 6 LC-02). |
| **L-c Validation** | Deterministic validation re-checks hard constraints from evidence, not from the proposal's own claims. |
| **L-d Evaluation** | PI-1/PI-2/PI-9 re-checked from independent evidence. |
| **L-e Approval** | Human approval with attributable `Subject`, validated by `validate_human_approver`. |
| **L-f Activation** | The activation resolver independently re-verifies scope ∈ the permitted enumeration before writing. |
| **L-g Monitoring** | Post-activation monitoring can auto-**rollback** (restores prior state; grants no authority) but never auto-promote. |

A single missed call site at L-b is caught by L-d/L-f. A forged approval at L-e
is caught by L-f. This layering is what makes "architecturally impossible"
defensible rather than aspirational.

---

## 7. Gate 10 Verdict

```
SELF-IMPROVEMENT SECURITY BOUNDARY: VERIFIED ENFORCED

Empirically confirmed against live production code:
  * 9 forbidden capabilities        -> all escalation attempts DENIED
  * unknown proposal kind           -> DENIED
  * malformed input (None/dict)     -> DENIED
  * policy mutation surface         -> ABSENT
  * legitimate proposal             -> permitted to PROPOSE only, with
                                       human_authorization mandatory
  * 11 adversarial tests            -> PASSING

All 12 Gate-10 requirements map to an existing, named, tested enforcement
point. Phase 19 needs NO new security mechanism.

CRITICAL INTEGRATION REQUIREMENT RECORDED:
  evaluate_learning_proposal currently has ZERO production callers.
  Phase 19 must create that call site as its first implementation step,
  or the certified boundary remains decorative exactly when it first
  becomes load-bearing.
```

---
| `GovernancePolicyEngine` | Human-approver validation (blocks AI self-approval) | `governance.py:96` |
| `HITLManager` | The human approval gate | `hitl.py:31` |
| `AuditEngine` | Records every lifecycle transition | `audit.py:38, 78` |
| `CredentialManager` | Purpose + project bound credential access | `engine.py:179` |
| `EgressPolicy` | Outbound DLP | `egress.py` |
| `ProjectScopedArtifactAccess` | Project isolation for learning artifacts | `artifacts/scoped_access.py:29` |

---

`set_policy`, `mutate`, `reload`, `update_policy` — **all False**. The guardrails
policy surface is fixed at construction; no model-reachable path can widen it.

### 2.6 Adversarial test suite

`packages/security/tests/test_ai_guardrails_adversarial.py -k learning`:
**11 passed**.

---
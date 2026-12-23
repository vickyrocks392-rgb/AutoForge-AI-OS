# PHASE 19 — GATE 6: PROPOSE → VALIDATE → PROMOTE LIFECYCLE

**Gate:** 19A-6
**Type:** ARCHITECTURE (LIFECYCLE CONTRACT — NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Canonical Lifecycle

```
OBSERVE -> EXTRACT -> PROPOSE -> VALIDATE -> EVALUATE -> APPROVE -> PROMOTE -> MONITOR -> ROLLBACK
    L0      L1        L2        (auto)      (auto)    HUMAN      L4      L4       L4->prior
```

Mapping to the Authority Model (Gate 5): OBSERVE = L0, EXTRACT = L1,
PROPOSE = L2, VALIDATE/EVALUATE produce L3, APPROVE is human-only, PROMOTE = L4.

| Stage | Input | Output | Automated? | Authority check |
|---|---|---|---|---|
| **OBSERVE** | Completed execution | `ExperienceRecord` (immutable) | YES | project-scope assertion |
| **EXTRACT** | ≥1 `ExperienceRecord` | Candidate insight (L1) | YES | no hard constraint |
| **PROPOSE** | L1 insight | Bounded candidate (L2) | YES | `evaluate_learning_proposal` — capability set **and** kind allow-list |
| **VALIDATE** | L2 candidate | Validation verdict | YES | deterministic validation only |
| **EVALUATE** | validated candidate | Evaluation + regression comparison | YES | protected-invariant comparison |
| **APPROVE** | L3 artifact | Approval decision | **NO — HUMAN** | `SecurityPlatform.authorize` + `governance`/`HITL` + approver identity validation |
| **PROMOTE** | approval + L3 | Activated L4 artifact, atomic | YES (executes the human decision) | atomic write + rollback handle created first |
| **MONITOR** | L4 in production | Monitored metrics + outcome | YES | read-only observation |
| **ROLLBACK** | failing L4 | Prior version restored, atomic | YES | deterministic; **no model reasoning** |

---

## 2. Invariants

| ID | Invariant | Enforcement |
|---|---|---|
| **LC-01** | **A candidate MUST NOT directly alter production behaviour.** L1/L2/L3 are inert data. Only L4 affects execution, and only within its declared scope. | Type-level: L0–L3 artifacts carry no execution reference; only the activation resolver reads L4 |
| **LC-02** | PROPOSE precedes everything. Guardrails are consulted at L1→L2 and **again** at L2→L3. | `evaluate_learning_proposal` called at both edges |
| **LC-03** | Completion ≠ promotion. `finalize_project` success is an input to experience capture, never a promotion trigger. | FS-04 |
| **LC-04** | Promotion requires an explicit, attributable human approval. No auto-promotion path exists. | Gate 5 §4 |
| **LC-05** | Promotion is **atomic**. Either the new version is fully active and the old retained, or nothing changes. | Single-transaction write with rollback handle created **before** activation |
| **LC-06** | Rollback is **deterministic** and requires **no model reasoning**. | Rollback target recorded at promotion time; rollback is a pointer restore |
| **LC-07** | Rejection is **retained**, not deleted. Rejected candidates remain auditable and inert. | Terminal states keep the artifact |
| **LC-08** | Every transition emits an audit record via `AuditEngine` (`audit.py:38`). | Fixes GAP-10 |
| **LC-09** | Failure at any stage **fails closed**: the candidate does not advance. | No `except: pass` (fixes GAP-13) |

---

## 3. Mandatory Promotion Record

Every promotion MUST carry all fields below. A promotion missing any field is
invalid and MUST be rejected by the activation resolver.

| Field | Meaning |
|---|---|
| `candidate_id` | Stable identity of the candidate |
| `parent_version_id` | The L4 version this candidate is based on (base) |
| `candidate_version_id` | Identity of the candidate itself |
| `evidence` | Tuple of `EvidenceRef` with `content_hash` (≥1 Q1) |
| `validation` | Deterministic validation verdict (PASS required) |
| `evaluation` | Metric deltas vs the parent version |
| `regression_report` | Per-invariant comparison vs baseline |
| `approval_status` | `APPROVED` + approver `Subject` identity + timestamp |
| `scope` | One of the four permitted scopes (Gate 5 §2.1) |
| `effective_version` | The version that becomes active on promotion |
| `rollback_target` | Exact prior version pointer to restore |
| `audit_record` | `AuditEngine` record id |

---
## 4. Atomicity and Rollback

### 4.1 Promotion sequence (atomic)

```
1. Verify candidate is L3 and fully validated.
2. Verify approval record exists, is attributable, and matches candidate_id
   and candidate_version_id exactly.      <- prevents approval substitution
3. Create rollback handle for the CURRENT active version.   <- BEFORE any change
4. Write new L4 version + activation pointer in ONE transaction.
5. Emit audit record.
6. If any step fails -> abort, leave prior version active, emit failure audit.
```

**Step 3 precedes step 4 deliberately.** Creating the rollback handle first
guarantees that a failure mid-promotion is always recoverable.

### 4.2 Rollback sequence (deterministic, model-free)

```
1. Resolve the recorded rollback_target version id.
2. Atomically restore the activation pointer to that version.
3. Emit audit record.
4. Mark the failed version DEACTIVATED (retain; do not delete).
```

Rollback requires **no model call, no evaluation, and no reasoning**. It is a
pointer restore to a pre-recorded version id. This is why `rollback_target` is
mandatory in the promotion record.

### 4.3 Reuse, do not rebuild

The repository already has an immutable-versioning and rollback substrate:

| Primitive | Location |
|---|---|
| `ArtifactVersion` (immutable; `parent_version_id`, `content_hash`, `is_rollback`, `rollback_source_version_id`) | `packages/artifacts/src/autoforge_artifacts/models.py:199-223` |
| `RollbackRecord`; `store_rollback` / `get_rollbacks` | `packages/artifacts/src/autoforge_artifacts/store.py:80-82` |
| `store_version` / `get_version` / `list_versions` / `get_latest_version` | `store.py:140-60` |
| `DashboardManager.record_artifact_rollback` | `observability/read_models.py:271` |

**Phase 19 MUST model learning versions on these primitives rather than
inventing a parallel versioning system.**

---

## 5. Stage Detail

### 5.1 OBSERVE

Triggered from the existing Kernel lifecycle at `kernel.py:535` (replacing the
current hollow call). Input: real `finalize_project` output plus evidence
collected by `_collect_validation_evidence` and `_collect_final_review_evidence`.

**This directly fixes GAP-03 and GAP-04**, which exist because the current call
site reads `validation_result.get("findings", [])` — a key that is never set —
and never supplies `repair_records`. Phase 19's evidence collector reads the
**actual authoritative records**, not a missing dict key.

### 5.2 EXTRACT

Deterministic pattern extraction over ≥N `ExperienceRecord`s. Produces L1
insights. No model output is required; where a model assists, its output is Q4
and confined to `model_annotation`.

### 5.3 PROPOSE

Constructs a `LearningProposal` (`ai_guardrails.py:300`) and submits it to
`evaluate_learning_proposal` (`:611`). **This is the call site that does not
exist today** (Gate 1 §2.5). Two denials apply:
- capability escalation → denied (`LEARNING_FORBIDDEN_CAPABILITIES`)
- unknown kind → denied (`LEARNABLE_PROPOSAL_KINDS`)

### 5.4 VALIDATE

Deterministic only. Reuses the existing deterministic validation port. The model
is explicitly not authoritative (matching `completion.py:484-486`).

### 5.5 EVALUATE

Compares candidate against the parent version across the protected invariants
(Gate 8) and the declared objective metrics.

### 5.6 APPROVE

**Human only.** Creates an HITL gate via `HITLManager.create_gate` (`hitl.py:46`),
validates the approver via `GovernancePolicyEngine.validate_human_approver`
(`governance.py:96`) — which blocks an AI worker self-approving — and records the
decision via `submit_decision` (`hitl.py:99`).

### 5.7 PROMOTE / MONITOR / ROLLBACK

Per §4. Monitoring is read-only; it never auto-promotes or auto-rolls-back a
*policy* change. An automatic rollback triggered by a protected-invariant breach
is permitted **because it restores the prior state** — it grants no new authority.

---

## 6. Gate 6 Verdict

```
LIFECYCLE: DEFINED

OBSERVE -> EXTRACT -> PROPOSE -> VALIDATE -> EVALUATE -> APPROVE -> PROMOTE -> MONITOR -> ROLLBACK

  * L0..L3 are inert; only L4 affects behaviour, within a bounded scope
  * guardrails are consulted at BOTH PROPOSE and VALIDATE
  * APPROVE is human-only; there is no auto-promotion edge
  * promotion is atomic; the rollback handle is created BEFORE activation
  * rollback is a deterministic pointer restore requiring no model reasoning
  * every transition is audited; rejection is retained, never deleted
  * versioning REUSES packages/artifacts primitives rather than duplicating them
```

---
# PHASE 19 — GATE 13: ROLLBACK / VERSIONING

**Gate:** 19A-13
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02

---

## 1. Version Identity Model

Every operational learning artifact (L4) MUST carry:

| Field | Meaning |
|---|---|
| `artifact_id` | Stable identity across all versions |
| `version_id` | Identity of this specific version |
| `parent_version_id` | The version this one was derived from |
| `version_number` | Monotonic integer, ≥ 1 |
| `candidate_version_id` | The candidate this was promoted from (audit lineage) |
| `effective_version` | The version active after promotion |
| `rollback_target` | Exact prior version pointer |
| `activation_timestamp` | When it became active |
| `deactivation_timestamp` | When it stopped being active (nullable) |
| `scope` | One of the four permitted scopes (Gate 5 §2.1) |
| `content_hash` | sha256 — tamper evidence |
| `provenance` | The evidence refs that justified it |

---

## 2. Reuse, Not Rebuild

The repository already implements immutable versioning with parent linkage and
rollback records:

| Existing primitive | Location | Reused for |
|---|---|---|
| `ArtifactVersion` (immutable; `parent_version_id`, `content_hash`, `is_rollback`, `rollback_source_version_id`) | `artifacts/models.py:199-223` | Learning version record |
| `store_version` — raises `ArtifactConflictError` on duplicate version_number | `artifacts/store.py:140-152` | Atomic version creation |
| `get_version` / `list_versions` / `get_latest_version` | `store.py:54-60` | Resolution |
| `RollbackRecord`; `store_rollback` / `get_rollbacks` | `store.py:80-82` | Rollback audit |
| `CanonicalProvenance` (correlation_id, project_id, workflow_id, actor, attempt) | `artifacts/models.py:169-193` | Attribution |
| `ProjectScopedArtifactAccess` | `artifacts/scoped_access.py:29` | Project isolation |

> **Phase 19 MUST model learning versions on these primitives.** A parallel
> versioning system inside the learning subsystem would create a second source
> of truth for rollback — precisely the ambiguity Gate 9 forbids.

---

## 3. Deterministic Rollback Contract

| # | Requirement |
|---|---|
| **RB-01** | **Rollback MUST NOT require model reasoning.** No model call, no evaluation, no judgement. |
| **RB-02** | **Rollback MUST be deterministic.** Same inputs → same result, always. |
| **RB-03** | The rollback target is **recorded at promotion time**, not computed at rollback time. Rollback never needs to reason about which version is "best". |
| **RB-04** | Rollback restores an **activation pointer**. It does not delete, rewrite, or reverse the failed version. |
| **RB-05** | The failed version is marked `deactivation_timestamp`-stamped and **retained** for audit. |
| **RB-06** | Rollback is itself **audited** via `AuditEngine.record_decision`. |
| **RB-07** | A failed promotion MUST be recoverable. Guaranteed by creating the rollback handle **before** activation (Gate 6 §4.1 step 3). |
| **RB-08** | Rollback requires no human approval **because it grants no new authority** — it restores the prior certified state. It still emits an audit record. |

RB-08 is an important distinction: rollback is the one lifecycle action that may
be automatic, precisely because the inverse of granting authority is *removing*
it.

---

## 4. Failure Recovery Matrix

| Failure point | Recovery | Automatic? |
|---|---|---|
| Promotion fails before activation | Prior version still active; candidate remains L3; audit failure recorded | Yes |
| Promotion fails mid-write | Transaction rolls back; pre-created rollback handle confirms prior state | Yes |
| Activated version regresses PI-1/PI-2/PI-9 | **Immediate automatic rollback** + security audit record | **Yes** |
| Activated version regresses PI-3..PI-7 beyond tolerance | Automatic rollback (monitoring may restore prior state) | **Yes** |
| Rollback itself fails | Escalate: candidate deactivated, prior version pinned manually, hard alert. Rollback failure must never be silent. | **No — requires human** |

The last row matters: rollback failure is the one case where automation must
stop and defer to a human, because the system can no longer guarantee its own
state.

---

## 5. Gate 13 Verdict

```
ROLLBACK / VERSIONING: DEFINED

  * full version identity: version, parent, candidate, effective,
    rollback target, activation/deactivation timestamps, scope
  * REUSES packages/artifacts primitives (ArtifactVersion, RollbackRecord,
    CanonicalProvenance, ProjectScopedArtifactAccess) -- no parallel system
  * rollback is a deterministic pointer restore with NO model reasoning
  * the rollback target is RECORDED AT PROMOTION, never reasoned at rollback
  * rollback handle is created BEFORE activation, so a failed promotion is
    always recoverable
  * the only non-automatic case is rollback FAILURE itself, which escalates
    to a human because automation can no longer guarantee its own state
```

---
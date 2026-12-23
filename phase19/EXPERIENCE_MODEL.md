# PHASE 19 — GATE 3: EXPERIENCE MODEL

**Gate:** 19A-3
**Type:** ARCHITECTURE (PROPOSED SCHEMA — NOT IMPLEMENTED)
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. What Constitutes an Authoritative Learning Experience

An authoritative learning experience is a **deterministically evidenced,
immutable, project-scoped snapshot of one completed execution**, assembled from
authoritative systems — never from model narration.

### 1.1 Evidence hierarchy (authoritative first)

| Tier | Source | Location | Determinism |
|---|---|---|---|
| **D1** | Deterministic validation results | `execution/evaluation.py` `EvaluationEngine`, `parse_test_output` (F-01 closed) | Fully deterministic (exit codes, parsed runner output) |
| **D1** | Completion gate verdict | `kernel/completion.py:290` `validate_completion`, `:637` `finalize_project` | Deterministic; authoritative over review (`:694`) |
| **D1** | Durable artifact catalog | `runtime/artifact_catalog.py` — staged/committed/retired, integrity-hashed | Deterministic |
| **D2** | Review Engine verdict | `packages/review/` | Hybrid — deterministic rules + AI findings; **AI portion is non-authoritative** |
| **D2** | Canonical events | `event_platform/persistence/EventHistoryStore`, `EventReader` (correlation-filtered, `event_reader.py:130`) | Deterministic record |
| **D2** | Runtime state transitions + checkpoints | `packages/runtime` | Deterministic |
| **D2** | Security audit records | `security/audit.py:23` | Deterministic |
| **D3** | Observability counters | `observability/read_models.py:37` | Deterministic aggregates |
| **N1** | **Model self-evaluation** | — | **NEVER AUTHORITATIVE.** See §1.3 |
| **N1** | **Model-generated narrative ("reflection")** | — | **NEVER AUTHORITATIVE.** |

### 1.2 Evidence requirements for an ExperienceRecord

A record may only be created when **all** hold:

1. A real `project_id` exists in Runtime State.
2. A real `workflow_id` correlation exists (`completion_module._project_workflow_id`, `completion.py:442`).
3. The completion gate actually ran (`_run_final_review`, `completion.py:529`) and produced a verdict.
4. Deterministic validation truth is attached when available
   (`_collect_validation_evidence`, `completion.py:475`) — distinguishing
   **"not applicable" (`None`)** from **"failed" (`passed=False`)**. This
   distinction already exists in production and MUST be preserved.
5. Artifact evidence was collected from the durable catalog
   (`_collect_final_review_evidence`, `completion.py:507`).
6. Redaction has been applied via `SecurityPlatform.redact_data()`
   (`security/engine.py:433`).

### 1.3 Non-authoritative sources — explicit prohibition

> **Model-generated self-evaluation MUST NOT be treated as authoritative
## 2. Proposed ExperienceRecord Schema (CONTRACT — NOT IMPLEMENTED)

> Presented as a Pydantic-shaped contract for review. **No file is created and
> no code is written at this gate.**

```python
class EvidenceRef(BaseModel):
    """A pointer to an authoritative record. Never embeds the payload."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: uuid.UUID
    source_kind: EvidenceSourceKind   # VALIDATION|COMPLETION|REVIEW|ARTIFACT
                                      # |EVENT|RUNTIME_STATE|AUDIT|TELEMETRY
    source_ref: str                   # e.g. "validation:<project>/<workflow>"
    observed_at: datetime             # timestamped, UTC
    content_hash: str                 # sha256 of referenced record -> tamper-evident

class ExperienceRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # -- Identity & attribution (immutable) --------------------------------
    experience_id: uuid.UUID          # immutable identity
    project_id: uuid.UUID             # project/workflow scoped
    workflow_id: str | None
    correlation_id: str | None        # canonical correlation (ADR-004)
    causation_id: str | None
    created_at: datetime              # timestamped, UTC
    created_by: str                   # attributable: always the platform, never a model

    # -- Snapshot of what was attempted ------------------------------------
    request_summary_hash: str         # hash, not raw prompt text (secret-safe)
    request_type: str
    scope: str
    strategy_id: str | None           # selected strategy, if any
    model_id: str | None              # selected model, if any
    node_id: str | None
    context_config_hash: str | None   # configuration fingerprint, not raw context

    # -- Deterministic evidence (authoritative) ---------------------------
    evidence: tuple[EvidenceRef, ...] # evidence-linked
    validation_truth: ValidationTruth # PASS | FAIL | NOT_APPLICABLE (never conflated)
    test_results: TestOutcome         # totals from D1, not model claims
    completion_verdict: str           # from finalize_project
    review_verdict: str | None
    review_findings: tuple[FindingRef, ...]   # refs, not model prose
    artifact_count: int
    execution_duration_s: float | None
    resource_usage: ResourceUsage | None
    retry_count: int
    recovery_count: int
    human_intervention_count: int     # HITL events

    # -- Security posture (hard constraint inputs) ------------------------
    security_violations: int          # MUST be 0 for any promotion path
    guardrail_denials: int

    # -- Non-authoritative annotation (typed as such) ----------------------
    # MAY contain model text. MUST NEVER contribute to a signal or score.
    model_annotation: str | None
    model_annotation_authoritative: Literal[False] = False
```

---

## 3. Required Properties (Verified Against Each)

| Required property | How the schema satisfies it |
|---|---|
| **Immutable** | `model_config = ConfigDict(frozen=True)`; no mutators; append-only store |
| **Attributable** | `created_by` is always the platform; `evidence[].source_kind` names the authoritative system |
| **Project/workflow scoped** | `project_id` (required) + `workflow_id` + `correlation_id`; no global records |
| **Timestamped** | `created_at` (UTC) and per-evidence `observed_at` |
| **Evidence-linked** | Every claim carries an `EvidenceRef` with `content_hash` |
| **Reproducible where possible** | Hashes + canonical correlation IDs allow reconstruction from authoritative stores |
| **Safe to replay** | Read-only projection; replaying produces an identical record; no side effects |
| **Safe to audit** | Content-addressed evidence refs are verifiable by an auditor without trusting learning |

---

## 4. Explicit Non-Goals for This Gate

Per Gate 3: **persistence is NOT implemented.** No store, no table, no writer.

Rationale: Gate 1 established there is currently **no durable learning
persistence at all** (GAP-02) and no `packages/learning` home (GAP-01). Adding
persistence now would be implementation at an architecture gate. The schema is
specified so implementation can begin deterministically after approval.

**A minimal exception will be justified only if** the implementing gate needs a
round-trip to prove the schema is serializable. That is an implementation-gate
decision, not this one.

---

## 5. Relationship to ADR-004

| Aspect | ADR-004 | Phase 19 `ExperienceRecord` |
|---|---|---|
| Nature | READ model contract | Immutable evidence snapshot |
| Ownership | *"Runtime does NOT own Engineering Experience"* | Owned by the Learning subsystem; **Runtime does not own it** |
| Composed from | events, runtime history, artifacts, tests, failures, metrics | **The same authoritative sources** (ADR-004-compliant) |
| Granularity | A trajectory view | One record per completed execution |
| Trajectory DB | Explicitly forbidden in Phase 0 | **Still forbidden in Phase 19** |

**Phase 19 does not create a trajectory database.** `ExperienceRecord` is a
point-in-time snapshot with evidence references, not a persisted trajectory
graph. If Phase 19 later needs trajectory materialization, that requires a new
ADR, not an implementation decision.

---

## 6. Gate 3 Verdict

```
EXPERIENCE MODEL: SPECIFIED, NOT IMPLEMENTED

An authoritative experience is defined as a deterministic, immutable,
project-scoped, evidence-linked snapshot assembled from D1/D2 sources.

The model-generated self-evaluation prohibition is STRUCTURAL, not advisory:
non-authoritative annotation is physically separated from every signal field
and is typed with a Literal[False] authoritative flag so it cannot be
mistaken for evidence.

Persistence is deliberately deferred. No file, no store, no schema code.
```

---
> evidence for any signal, any score, or any promotion decision.**

This is not a guideline; it is a structural property. `ReusableLesson.summary`
is model-adjacent text and today carries a **hardcoded confidence of 1.00**
(`learning_engine.py:101`). It therefore cannot enter the Phase 19 evidence
chain. Model text may only appear as a *non-authoritative annotation* field,
clearly typed as such, and it may never contribute to a signal.

---
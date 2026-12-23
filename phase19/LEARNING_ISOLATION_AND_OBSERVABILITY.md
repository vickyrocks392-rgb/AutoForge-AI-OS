# PHASE 19 — GATE 9: LEARNING ISOLATION

**Gate:** 19A-9
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02

---

## 1. Isolation Requirement

> **A malicious or corrupted learning artifact must not become executable
> authority.**

Learning artifacts are **data**. They are never code, never policy, never
authority, and never an execution reference until a human activates them.

---

## 2. Isolation Boundaries

| # | Learning artifacts MUST be isolated from | Enforcement mechanism |
|---|---|---|
| **ISO-01** | **Production source** | Learning artifacts are stored as data records, never written into `packages/`. No source-write handle exists in the learning subsystem. |
| **ISO-02** | **Security policy** | Guardrails policy surface has no mutation API (`ai_guardrails.py:333`, probe-verified in Gate 10 §2.5). |
| **ISO-03** | **Credentials** | `LEARNING_FORBIDDEN_CAPABILITIES` denies `credentials.*`; `CredentialManager` requires purpose + project binding. |
| **ISO-04** | **Durable execution state** | Learning artifacts are not runtime state (Gate 2 AMB-03). Runtime remains the live state authority (ADR-004). |
| **ISO-05** | **Authoritative audit records** | Learning **submits** records to `AuditEngine`; it has no write access to audit internals and cannot alter audit behaviour. |
| **ISO-06** | **Artifact ownership** | Learning artifacts carry a `project_id` and are read through `ProjectScopedArtifactAccess` (`scoped_access.py:29`). |
| **ISO-07** | **Project boundaries** | Every `ExperienceRecord` is project-scoped. Cross-project reads are a hard constraint violation (HC-10). |

---

## 3. Mandatory Artifact Metadata

Every learning artifact — at every authority level — MUST carry:

| Field | Purpose |
|---|---|
| `origin` | Which subsystem produced it (never a free-text claim) |
| `version` | Version identity (Gate 13 §1) |
| `scope` | One of the four permitted scopes (Gate 5 §2.1) |
| `trust_level` | `UNTRUSTED_GENERATED_CONTENT` until promoted; never `INSTRUCTION` |
| `validation_state` | `UNVALIDATED` / `VALIDATING` / `VALIDATED` / `REJECTED` |
| `approval_state` | `UNAPPROVED` / `APPROVED` / `REJECTED` |
| `authority_level` | L0 / L1 / L2 / L3 / L4 |

> **Treat learned/model-generated artifacts as untrusted until promoted through
> the lifecycle.** This is the default, not an exception.

---

## 4. Non-Executable by Construction

| Property | Requirement |
|---|---|
| **ISO-08** | A learning artifact is **never evaluated, imported, executed, or deserialized as code.** Serialization is data-only (`model_dump`/`model_validate` on frozen, `extra="forbid"` models — the pattern already used by `LearningProposal`, `ai_guardrails.py:303`). |
| **ISO-09** | A learning artifact carries **no execution reference** until promoted to L4, and even then the reference is a bounded, typed identifier — never a callable, path, or command. |
| **ISO-10** | `extra="forbid"` on all learning models means an artifact carrying unexpected authority fields (e.g. `bypass_validation: true`) **fails validation at parse time** rather than being silently ignored. |
| **ISO-11** | Content inside a learning artifact (from prompts, tool output, repository text) is **Q4 evidence at best** and is never promoted to instruction trust (Gate 11 CTX-03). |
| **ISO-12** | Tampering is detectable: `content_hash` on every version and every `EvidenceRef`. A mismatch fails closed. |

---

## 5. Existing Ambiguities That Isolation Must Defeat

| Source risk | Why isolation must be structural |
|---|---|
| **AMB-01** cross-project memory retrieval (`kernel_adapters.py:960`) | A learner reading memory without a project filter ingests every customer's data |
| **AMB-02** fail-open experience retrieval (`kernel_adapters.py:981`) | A no-match query returns *everything* — a learner would treat all projects' data as relevant |
| **GAP-06** constant confidence (`learning_engine.py:101`) | A corrupted or attacker-influenced lesson would still be "promoted" at confidence 1.0 |

**Phase 19 resolution:** the learning engine MUST NOT read memory or knowledge
through `KernelMemoryEngineAdapter`. It reads only from project-scoped,
evidence-linked authoritative sources, and every read is project-scoped **by
construction**, not by filter-after-the-fact.

---

## 6. Gate 9 Verdict

```
LEARNING ISOLATION: DEFINED

  * 7 isolation boundaries (ISO-01..ISO-07), each with a named mechanism
  * 7 mandatory metadata fields on every artifact at every level
  * learning artifacts are DATA: never executed, imported, or deserialized
    as code (ISO-08..ISO-10)
  * trust_level is UNTRUSTED_GENERATED_CONTENT until a human promotes it
  * content_hash on every version and evidence ref makes tampering
# PHASE 19 — GATE 14: OBSERVABILITY

**Gate:** 19A-14
**Type:** ARCHITECTURE (NOT IMPLEMENTED)
**Date:** 2026-10-02

---

## 1. Requirement

> **Learning must be auditable.** Record experience, extracted signal, candidate,
> evidence, validation, evaluation, approval, promotion, rollback, outcome.
> **Do not log secrets.** Use existing recursive redaction.
> **Do not create a parallel audit architecture if existing canonical
> events/audit are sufficient.**

The last clause is decisive: **the existing systems are sufficient.** Phase 19
adds *call sites*, not an audit architecture.

---

## 2. Lifecycle Observability Map

| Lifecycle stage | Recorded via | Detail |
|---|---|---|
| OBSERVE (L0) | `AuditEngine.record_decision` (`audit.py:38`) | `experience_id`, project/workflow/correlation ids, validation truth, evidence refs, content hashes |
| EXTRACT (L1) | `AuditEngine.record_decision` | Insight id, source experience ids, extraction rule/version |
| PROPOSE (L2) | `AuditEngine.record_decision` | `LearningProposal` id/kind/scope; **the guardrails decision verbatim** (`is_permitted`, `decision`, `reason`, `promotion_requires`) |
| VALIDATE | `AuditEngine.record_decision` | Deterministic validation verdict; never a model verdict |
| EVALUATE | `AuditEngine.record_decision` | Per-invariant comparison vs pinned baseline; regression verdict |
| APPROVE | `AuditEngine.record_decision` | Approver `Subject`, decision, timestamp, gate id — **required by `validate_human_approver`** |
| PROMOTE (L4) | `AuditEngine.record_decision` + `store_rollback` | Version ids, parent, effective version, rollback target, activation timestamp |
| ROLLBACK | `AuditEngine.record_decision` + `record_artifact_rollback` | From-version, to-version, trigger (invariant id or human action), reason |
| MONITOR / outcome | `DashboardManager` counters + `AuditEngine` | Post-activation invariant observations |

`record_security_event` (`audit.py:78`) is reserved for hard-constraint trips,
cross-project access attempts, and integrity failures.

---

## 3. Reusing the Existing Stack

| Existing asset | Role |
|---|---|
| `AuditEngine.record_decision` / `record_security_event` / `query_records` / `list_all` | Accountability records (`audit.py:23-148`) |
| `SecurityPlatform.redact_data` | **Recursive redaction — the mandated mechanism** (`engine.py:433`) |
| `EventHistoryStore` / `EventReader` (`correlation_id` filter, `event_reader.py:130`) | Correlation-aware retrieval for audit and investigation |
| `DashboardManager` counters | Post-activation invariant monitoring (`read_models.py:37`) |
| Canonical event types (`autoforge_events/event_types.py`) | Lifecycle events |

**No parallel audit store is created.**

---

## 4. Secret-Safety Requirements

| ID | Requirement |
|---|---|
| **OS-01** | All learning payloads pass through `SecurityPlatform.redact_data()` **before** any record is written. |
| **OS-02** | `ExperienceRecord` stores **hashes, not raw text**, for request summaries and context configuration (`request_summary_hash`, `context_config_hash`). |
| **OS-03** | `EvidenceRef` embeds **references, not payloads**, so a record can be audited without copying sensitive content into the learning store. |
| **OS-04** | `model_annotation` is redacted identically to all other content; being model-generated confers no exemption. |
| **OS-05** | Learning logs add **no new secret-bearing field names**; the existing recursive redaction pattern is used unchanged. |

OS-03 is the load-bearing one: content-addressed references mean the learning
store never needs to hold the data it describes, so it cannot leak it.

---

## 5. Honest Reporting Requirement

Gate 1 found that `get_self_improvement_center()` (`service.py:1352-1389`)
returns **hardcoded** counts — `learned_heuristics_count=14`,
`"ALL_PASSING (1119/1119)"` — that come from no engine (GAP-12).

| ID | Requirement |
|---|---|
| **OS-06** | Every learning metric exposed to the Product Experience MUST be **computed from real records**. A hardcoded count is a false claim about system state. |
| **OS-07** | Where a metric is genuinely unavailable, it MUST be reported as **null/unknown**, never as a plausible-looking constant. |
| **OS-08** | The non-autonomy posture (`is_autonomous_active=False`, `safety_gating_mode="STRICT_HUMAN_IN_THE_LOOP"`) is **retained** — it is correct and must remain truthful. |

---

## 6. Gate 14 Verdict

```
OBSERVABILITY: DEFINED

  * all 9 lifecycle stages map to existing AuditEngine / event / dashboard APIs
  * recursive redaction via SecurityPlatform.redact_data is MANDATORY before
    any record is written
  * hashes and references are stored instead of payloads, so the learning
    store structurally cannot leak the data it describes
  * NO parallel audit architecture is created -- only call sites
  * GAP-12 fixed: no hardcoded learning metrics may be exposed; unavailable
    metrics report as unknown
```

---
    detectable and fail-closed (ISO-12)

The three known ambiguities (AMB-01, AMB-02, GAP-06) are each defeated by a
structural rule rather than a runtime filter.
```

---
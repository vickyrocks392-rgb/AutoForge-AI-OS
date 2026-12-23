# PHASE 19 — GATE 2: MEMORY vs KNOWLEDGE vs LEARNING BOUNDARY

**Gate:** 19A-2
**Type:** READ-ONLY ARCHITECTURAL AUDIT
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Purpose

Establish and enforce the boundaries between six adjacent concepts in the
current architecture. These are routinely conflated. They are **not** merged
here, and no working system is redesigned merely for naming consistency.

---

## 2. Concept Definitions (Canonical for Phase 19)

| Concept | Definition | One-line test |
|---|---|---|
| **MEMORY** | What happened / what was observed | Can it answer "what did we see?" |
| **KNOWLEDGE** | What the system currently knows or stores as reusable information | Can it answer "what do we believe to be true?" |
| **LEARNING** | How experience changes future behaviour or knowledge | Can it answer "what will we do differently?" |
| **CONTEXT ENGINEERING** | How relevant information is selected and assembled for a task | Does it decide *what enters the prompt*? |
| **CONTEXT COMPACTION** | How iterative context is compressed while preserving required information and trust | Does it *shrink* an existing context without losing trust? |
| **RUNTIME STATE** | Current execution state | Is it the *live* state of an in-flight project? |
| **AUDIT** | Authoritative historical/security record | Is it an immutable accountability record? |

---

## 3. Current Architecture Per Concept

### MEMORY — declared, unimplemented

| Property | Value |
|---|---|
| Roadmap package | `packages/memory` (ROADMAP.md:1601) |
| Actual content | **`README.md` only.** No `src/`, no code, no `pyproject.toml`. |
| Implementation | `KernelMemoryEngineAdapter` (`kernel_adapters.py:917`) — a RAM dict |
| ADR-005 status | *"Memory Platform (future)"*; Memory = *"Preserves and recalls experience/context"* |
| ADR-004 status | Runtime does NOT own Experience; *"No trajectory database is created in Phase 0"* |

**Verdict: Memory is a declared boundary with an in-RAM placeholder.** It
correctly does no pattern extraction — but it also does no persistence.

### KNOWLEDGE — implemented, bypassed by learning

| Property | Value |
|---|---|
| Package | `packages/knowledge_platform` (substantial: fusion, consensus, contradiction detection, trust scoring, citations, provenance) |
| Real `promote()` | `core/knowledge_engine.py:346` — returns a `KnowledgeItem` with a computed trust score, publishes `knowledge.promoted` |
| What learning actually uses | `KernelKnowledgeEngineAdapter` (`kernel_adapters.py:991`), constructed with `knowledge_platform=None` (`composition_root.py:307`) |
| Effect | Learning's `promote()` appends to a Python list. Trust scoring, contradiction detection, and fusion are **never invoked by learning.** |

**Verdict: a capable Knowledge Platform exists and is bypassed.** GAP-08.

### LEARNING — wired, hollow

As established in Gate 1: production-wired, two of three branches dead, constant
confidence, RAM persistence, no consumer.

### CONTEXT ENGINEERING — implemented, trust-routed

| Property | Value |
|---|---|
| File | `packages/execution/src/autoforge_execution/context_builder.py` |
| Class | `EngineeringContextBuilder` (`:80`), `assemble_context()` (`:140`) |
| Sources | workspace files (`:199`), memory (`retrieve_memory`, `:224`), RAG/knowledge (`:233`/`:243`), prior iterations, last evaluation, last diagnosis |
| Trust | Every block routed through `TrustBoundary` |
| CE stage | `_apply_context_engineering()` (`:662`), `_build_candidates()` (`:279`), `_resolve_budget()` (`:581`) |
| Compaction | `_apply_compaction()` (`:476`) |
| Boundary exclusion | Compaction bookkeeping artifacts excluded from candidate discovery via `is_compaction_bookkeeping_artifact` (`:195-211`) — a genuine, narrow, documented boundary isolation |

**Verdict: the most mature of the six.** It composes Memory and Knowledge
without duplicating them (ADR-003 honoured). It is also a legitimate Phase 19
learning *target* (context-selection strategy).

### CONTEXT COMPACTION — implemented, trust-preserving

| Property | Value |
|---|---|
| Module | `packages/execution/src/autoforge_execution/compaction/` |
| Durable records | `<workspace>/artifacts` (same tree the context scan walks — hence the exclusion predicate above) |
| Trust preservation | `TrustBoundary.redact_trust_from_compaction()` (`trust_boundary.py:261`) downgrades non-system `INSTRUCTION` -> `DATA` |

**Verdict: implemented and trust-aware.** Certified; not reopened here.

### RUNTIME STATE — authoritative

| Property | Value |
|---|---|
| Package | `packages/runtime` |
| Role | Live state authority. ADR-004: *"Runtime does NOT own Engineering Experience"* |
| Holds | Project state, transitions, checkpoints, `memory_entries` (which the Memory adapter writes into, `kernel_adapters.py:950-958`) |
| Artifact catalog | `runtime/artifact_catalog.py` — durable, staged/committed/retired lifecycle |

**Verdict: authoritative and working.** ADR-004's ownership boundary is
respected in intent.

### AUDIT — implemented, unused by learning

| Property | Value |
|---|---|
| File | `packages/security/src/autoforge_security/audit.py:23` |
| Methods | `record_decision`, `record_security_event`, `query_records`, `list_all` |
| Canonical events | `packages/event_platform/.../persistence/` — `EventHistoryStore`, `EventReader` with `correlation_id` filtering (`event_reader.py:130`) |
| Learning involvement | **Zero.** |

**Verdict: implemented and authoritative; completely disconnected from
learning** (GAP-10).

---
## 4. Identified Architectural Ambiguities

| ID | Ambiguity | Severity | Resolution for Phase 19 |
|---|---|---|---|
| **AMB-01** | **`retrieve_memory()` has no project filter.** `kernel_adapters.py:960-969` iterates `_local_memories.values()` — every project. Any future learner reading "memory" would ingest every customer's data. | HIGH | Phase 19 **must not** use `retrieve_memory()` for learning. Require project-scoped retrieval (reuse `ProjectScopedArtifactAccess`). |
| **AMB-02** | **`retrieve_experience()` fails open.** `kernel_adapters.py:981` — `return matched if matched else memories`. A query matching nothing returns **all** memories. | HIGH | Phase 19 must never treat "no match" as "everything". Absence of evidence is not evidence. |
| **AMB-03** | **Learning writes into Runtime State.** `KernelMemoryEngineAdapter.store_memory()` inserts `MemoryEntry` into `runtime.runtime_state.memory_entries` (`kernel_adapters.py:950`). | MEDIUM | A learning observation is not runtime state. Phase 19 keeps learning artifacts out of Runtime State, preserving ADR-004 ownership. |
| **AMB-04** | **`confidence` conflates "model confidence" with "evidence quality."** The field is a hardcoded constant in the engine, but the Knowledge Platform uses `confidence`/`trust_score` for calibrated measures. | MEDIUM | Phase 19 must define **evidence quality** separately from **model confidence**, and never let model confidence raise evidence quality. |
| **AMB-05** | **"Promotion" means two different things.** `learning_engine.promote()` (RAM list append) vs `KnowledgeEngine.promote()` (trust-scored `KnowledgeItem` + event). | MEDIUM | Phase 19 must use "promotion" only for the **gated lifecycle** transition, never conflate it with a memory write. |
| **AMB-06** | **ADR-004 "Engineering Experience" vs Phase 19 "Experience Record".** Same domain, different granularity and ownership. | LOW | Phase 19 defines **ExperienceRecord** as an immutable, project-scoped evidence snapshot derived *from* ADR-004 read-model sources. It does not redefine or replace ADR-004. |
| **AMB-07** | **Context Engineering is both a consumer and a candidate target.** If learning optimizes context selection, learning shapes its own input. | MEDIUM | Feedback-loop risk. Learning may **recommend** context strategy; the CE engine executes, and the TrustBoundary remains unconditional. See Gate 16 #15. |

---

## 5. Explicit Non-Merges (Standing Rules for Phase 19)

1. **Memory does NOT learn.** Memory preserves and recalls. It never extracts
   patterns and never changes behaviour. (ADR-005 clause 1, honoured today.)
2. **Learning does NOT own Memory or Knowledge.** It *reads* them and *proposes*
   changes to them. It never becomes their storage authority.
3. **Learning does NOT own Runtime State.** Runtime remains the live state
   authority (ADR-004). Experience materialization is a *read projection*.
4. **Learning does NOT write Audit.** The Audit Engine writes. Learning supplies
   evidence; it never authors its own accountability record.
5. **Context Engineering does NOT learn.** CE selects and assembles; it does not
   decide that it should be assembled differently next time.
6. **Knowledge does NOT auto-accept learning.** A promoted item must pass the
   Knowledge Platform's own contradiction/trust checks. Learning cannot bypass
   them by writing to a list.

---

## 6. Gate 2 Verdict

```
BOUNDARY STATUS: DEFINED, TWO HIGH-SEVERITY VIOLATIONS PRESENT

The conceptual boundaries in ADR-003/004/005 are sound and correctly
documented. The implementations violate them in two measurable ways:

  AMB-01  cross-project memory retrieval (no project filter)
  AMB-02  fail-open experience retrieval (no-match returns everything)

Both are in KernelMemoryEngineAdapter and both would become security
vulnerabilities the moment learning reads through them.

Phase 19 therefore adopts a hard rule:

  THE LEARNING ENGINE MUST NOT READ MEMORY OR KNOWLEDGE THROUGH THE
  EXISTING KernelMemoryEngineAdapter. It reads only from
  project-scoped, evidence-linked authoritative sources.

No redesign of Memory/Knowledge/Runtime is proposed or required. The working
systems stay as they are. Phase 19 routes around them.
```

---
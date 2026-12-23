# PHASE 19 — GATE 1: EXISTING LEARNING / SYSTEM AUDIT

**Gate:** 19A-1
**Type:** READ-ONLY
**Date:** 2026-10-02
**Audited HEAD:** `5d975bcfd3b32ab29ab0c8a69228913852af910f`

---

## 1. Method

Searched the entire tracked repository (`git ls-files`, 1347 files) plus the
full working tree for every Phase 19 concept:

learning · self-improvement · adaptation · feedback · experience · performance
history · evaluation · optimization · reflection · strategy selection · policy
update · model selection · routing adaptation · reward · scoring · outcomes ·
failure analysis · lessons · memory · knowledge · pattern extraction ·
improvement proposals · candidate policies · promotion · rollback ·
experimentation · A/B testing · historical execution data

Each hit was classified by reading the actual source, not the name. **A
component's name is never taken as evidence that it learns.**

---

## 2. Component Register

### 2.1 `EngineeringLearningEngine` — the canonical Learning Engine

| Field | Value |
|---|---|
| File | `packages/kernel/src/autoforge_kernel/learning_engine.py` |
| Class | `EngineeringLearningEngine` |
| Method | `async reflect_and_learn(project_id, execution_summary, review_findings=None, repair_records=None) -> List[ReusableLesson]` |
| Purpose | Reflect on execution evidence, extract `ReusableLesson`s, write to Memory, promote to Knowledge |
| Status | **PRODUCTION** |
| Production caller | `packages/kernel/src/autoforge_kernel/kernel.py:535` and `:544` |
| Wired in | `composition_root.py:310` (constructed), `:533` (Kernel), `:550` (AutoForgeSystem) |
| Tests | `test_canonical_learning_lifecycle.py` (1 passed), `test_architecture_reconciliation_e2e.py:245` |
| Persistence | **NONE.** See GAP-02. |
| Authority | **NONE.** It cannot approve, activate, or mutate behaviour. |
| Inputs | `execution_summary` (Kernel `finalize_project` result), `review_findings` (**always empty — GAP-03**), `repair_records` (**never passed by production — GAP-04**) |
| Outputs | `List[ReusableLesson]`; Memory write; Knowledge promote; a `PROJECT_COMPLETING` event |
| Mutates state? | Yes — writes into Memory and Knowledge adapters |
| Affects future execution? | **No.** Nothing reads promoted learnings back into execution. See GAP-05. |
| Actually wired? | **Yes** — invoked in the canonical lifecycle, proven by a regression test that fails if wiring is removed |

**Verdict: PRODUCTION, but substantially hollow.** It runs on every completed
project yet receives almost no real evidence, and nothing it produces can
influence any future behaviour.
### 2.2 `ReusableLesson`

| Field | Value |
|---|---|
| File | `packages/kernel/src/autoforge_kernel/learning_engine.py:24` |
| Model | `lesson_id, project_id, category, summary, context, confidence, created_at` |
| Consumers | **Tests only** (`test_architecture_reconciliation_e2e.py`). No production consumer. |
| Status | **TEST-ONLY** (as a type consumed anywhere meaningful) |

`confidence` is **hardcoded per branch**, never computed from evidence:
`0.95` for repairs, `0.90` for HIGH/CRITICAL findings, `1.00` for project
summary. It is a constant, not a measurement. See GAP-06.

---

### 2.3 `KernelMemoryEngineAdapter`

| Field | Value |
|---|---|
| File | `packages/composition/src/autoforge_composition/kernel_adapters.py:917` |
| Class | `KernelMemoryEngineAdapter` |
| Purpose | Satisfy Kernel's `MemoryEngine` ABC |
| Status | **PRODUCTION** |
| Persistence | `_local_memories: dict[str, list[dict]]` — **in-process RAM** (`:925`). Also writes `MemoryEntry` into `runtime.runtime_state.memory_entries` when present (`:950`) |
| **Project isolation** | **BROKEN.** `retrieve_memory()` (`:960`) and `retrieve_experience()` (`:971`) iterate **all** projects' memories with no project filter. See GAP-07. |

The `packages/memory/` package the roadmap names as the Memory Engine contains
**only a README** — no `src/`, no code, no `pyproject.toml`. There is no real
Memory Platform. See GAP-01.

---

### 2.4 `KernelKnowledgeEngineAdapter`

| Field | Value |
|---|---|
| File | `packages/composition/src/autoforge_composition/kernel_adapters.py:991` |
### 2.5 `AIGuardrailsEngine.evaluate_learning_proposal()` — the security boundary

| Field | Value |
|---|---|
| File | `packages/security/src/autoforge_security/ai_guardrails.py:611` |
| Models | `LearningProposal` (`:300`), `LearningProposalDecision` (`:314`) |
| Contract sets | `LEARNABLE_PROPOSAL_KINDS` (`:273`), `LEARNING_FORBIDDEN_CAPABILITIES` (`:285`) |
| Status | **PRODUCTION — certified** |
| **Production callers** | **ZERO.** `grep -rn 'evaluate_learning_proposal' --include='*.py' packages apps services` returns only the definition. |
| **Test callers** | `packages/security/tests/test_ai_guardrails_adversarial.py` — 11 tests, all passing |
| Enforcement point | The method itself, at proposal-evaluation time |

**Verdict: PRODUCTION-SURFACE, UNWIRED-FROM-LEARNING (DEAD from the learning
path).** The boundary is real, correct, and tested — but **no learning
component ever calls it.** It is a sealed door with no room built next to it.

This is the single most important finding of Gate 1: the security control
that Phase 19 declares "authoritative and already enforced" is **enforced at
zero call sites in the learning path.** It is enforced only against tests.

---

### 2.6 `SelfImprovementResponse` — the Product Experience shell

| Field | Value |
|---|---|
| File | `apps/api/src/autoforge_api/models.py:149`, `apps/api/src/autoforge_api/service.py:1352` |
| Method | `get_self_improvement_center()` |
| Status | **PRODUCTION — HARDCODED DISPLAY SHELL** |
| Data | Two **hardcoded literal** heuristics (`LRN-001`, `LRN-002`), `learned_heuristics_count=14`, `"ALL_PASSING (1119/1119)"` — **all fabricated constants**, not read from any engine |
| Safety posture | `is_autonomous_active=False`, `safety_gating_mode="STRICT_HUMAN_IN_THE_LOOP"` |
| Test | `apps/api/tests/test_api_behavioral_criteria.py:272` asserts non-autonomy |

This shell claims 14 learned heuristics and 1,119 passing tests. **None of
those numbers come from the Learning Engine.** Fabricated counts presented as
a learning surface are an honesty defect Phase 19 must correct or remove.

---

### 2.7 `get_engineering_experience()` — the ADR-004 read model

| Field | Value |
|---|---|
| File | `apps/api/src/autoforge_api/service.py:1393` |
| Status | **PRODUCTION — HARDCODED** |
| Data | Two literal trajectory dicts (`traj-001`, `traj-002`) with literal `evaluation_score`, `latency_ms` |
| Test | `apps/api/tests/test_api_behavioral_criteria.py:74` |

ADR-004 defines Engineering Experience as a **provenance-aware, correlation-aware
READ model composed from authoritative sources**. The implementation is static
Python literals. See GAP-09.

---

### 2.8 `DefaultStrategicEngine`

| Field | Value |
|---|---|
| File | `packages/kernel/src/autoforge_kernel/strategic_engine.py` |
| Status | **PRODUCTION, but a template emitter** |
| Adaptivity | **NONE.** Emits fixed `REQ-00N` / `ADR-PROJECT-00N` / `AC-00N` shapes; only `language`, `framework`, `scope`, and a substring check for "research" vary. |
| Learning involvement | None. `ai_provider` and `model_router` are stored and **never used**. |

The most valuable *Phase 19 target* in the repo — planning preference is a
legitimate learning surface — but it learns nothing today.

### 2.10 `AuditEngine`

| Field | Value |
|---|---|
| File | `packages/security/src/autoforge_security/audit.py:23` |
| Methods | `record_decision()` (`:38`), `record_security_event()` (`:78`), `query_records()` (`:123`), `list_all()` (`:148`) |
| Status | **PRODUCTION** |
| Learning involvement | **None.** No learning event is ever recorded. See GAP-10. |

---

### 2.11 `DashboardManager` (Observability read models)

| Field | Value |
|---|---|
| File | `packages/observability/src/autoforge_observability/read_models.py:37` |
| Relevant counters | `record_execution_failed`, `record_task_retry`, `record_execution_recovery`, `record_review_completed(passed, duration_ms)`, `record_hitl_approval_decided`, `record_worker_completed(success)`, `record_artifact_rollback`, `record_model_call(..., cost, latency_ms)`, `increment_security_violation` |
| Status | **PRODUCTION** |
| Learning involvement | **None.** Rich, already-instrumented metrics exist and are **never read by learning**. See GAP-11. |

---

### 2.12 `SecurityPlatform` facade

| Field | Value |
|---|---|
| File | `packages/security/src/autoforge_security/engine.py:63` |
| Accessors | `.guardrails` (`:102`), `.trust_boundary` (`:106`), `.governance` (`:167`), `.hitl` (`:171`), `.credentials` (`:179`), `.sandbox` (`:183`), `.audit` (`:187`), `.authorization` (`:163`), `.redact_data()` (`:433`) |
| Tamper resistance | `AIGuardrailsEngine` has **no** `set_policy`/`mutate`/`reload` (deliberate, `:333`) |
| Learning involvement | **None.** Phase 19 must integrate, not duplicate. |

---

### 2.13 Other examined-and-classified

## 3. Production Call Graph (learning path only)

```
Kernel.execute_project(project_id)                      kernel.py:442
  |- Step 4  orchestration_engine.orchestrate(...)       kernel.py:486
  |- Step 5  completion_module.validate_completion(...)   kernel.py:490
  |            \- returns dict WITHOUT "findings" key     completion.py:303-440
  |- Step 5  completion_module.finalize_project(...)      kernel.py:509
  |            |- re-validates                            completion.py:648
  |            |- _run_final_review()  (mandatory gate)   completion.py:669
  |            |- deterministic validation OVERRIDES review completion.py:694
  |            \- emits PROJECT_FINISHED                   completion.py:721
  \- Step 6  learning_engine.reflect_and_learn(...)       kernel.py:535   <-- ONLY LEARNING CALL SITE
             |- builds ReusableLesson objects             learning_engine.py:64-103
             |    |- repair_strategy   (needs repair_records)   <-- NEVER SUPPLIED
             |    |- defect_prevention (needs review_findings)  <-- ALWAYS []
             |    \- project_summary   (always, confidence=1.0) <-- ALWAYS FIRES
             |- memory_engine.store_memory(...)            learning_engine.py:108
             |    \- KernelMemoryEngineAdapter._local_memories.append(...) kernel_adapters.py:947
             |       (RAM only; optionally MemoryEntry into runtime_state)
             |- knowledge_engine.promote(...)              learning_engine.py:124
             |    \- KernelKnowledgeEngineAdapter._promoted_learnings.append(...) kernel_adapters.py:1020
             |       (RAM list only -- real KnowledgeEngine NOT used)
             \- publish PROJECT_COMPLETING {"lessons_extracted": N}  learning_engine.py:131
                    |
                    v  (nothing reads any of this)
              +--------------------------------------------------+
              |  DEAD END -- no consumer                         |
              |  * memory never re-read for planning             |
              |  * knowledge never re-read for routing/context   |
              |  * lessons never influence behaviour             |
## 5. Gaps

| ID | Severity | Gap |
|---|---|---|
| **GAP-01** | HIGH | `packages/learning/` (named in ROADMAP.md:834, 1602) does not exist. `packages/memory/` is empty. No home for learning state. |
| **GAP-02** | HIGH | **No durable learning persistence.** Both Memory and Knowledge adapters store in process RAM (`kernel_adapters.py:925`, `:998`). All learning is lost on restart. |
| **GAP-03** | HIGH | **The learning engine receives no evidence.** `kernel.py:538` reads `validation_result.get("findings", [])`, but `completion.py` never sets a `"findings"` key (verified: 0 occurrences of `findings` in the file). Branch 2 is **permanently dead**. |
| **GAP-04** | HIGH | **Repair records are never supplied.** `repair_records` is passed only from tests. Branch 1 is **permanently dead** in production. |
| **GAP-05** | HIGH | **No feedback into future execution.** Nothing reads memory/knowledge/lessons during planning, routing, or context assembly. Learning cannot change behaviour. |
| **GAP-06** | HIGH | **`confidence` is a hardcoded constant** (0.95 / 0.90 / 1.00), never derived from evidence. The `>= 0.90` promotion gate is a tautology -- every lesson passes. |
| **GAP-07** | HIGH | **Cross-project learning leakage.** `retrieve_memory()` and `retrieve_experience()` iterate all projects with no filter (`kernel_adapters.py:960-981`). `retrieve_experience` also **returns all memories when the query matches nothing** (`:981`) -- a fail-open retrieval bug. |
| **GAP-08** | MEDIUM | **Real Knowledge Platform bypassed.** `KernelKnowledgeEngineAdapter(knowledge_platform=None)` ignores the platform's `promote()`, trust scoring, and contradiction detection. |
| **GAP-09** | MEDIUM | **ADR-004 unimplemented.** Engineering Experience is two hardcoded dicts. |
| **GAP-10** | MEDIUM | **No audit.** Zero learning actions are recorded by `AuditEngine`. |
| **GAP-11** | MEDIUM | **Rich telemetry ignored.** Dashboard counters (retries, recoveries, review pass rate, latency, cost, security violations) are never read by learning. |
| **GAP-12** | MEDIUM | **Self-improvement center fabricates its numbers** (`service.py:1352-1389`). |
| **GAP-13** | LOW | **Learning failures are swallowed.** `except Exception: logger.warning` at `learning_engine.py:116, 125, 139` and `kernel.py:540, 548` -- silent evidence loss. |
| **GAP-14** | LOW | **Duplicate `PROJECT_COMPLETING` event.** Learning re-publishes an event the Kernel already published (`learning_engine.py:133`), muddying the canonical stream. |

---

## 6. Gate 1 Verdict

```
EXISTING LEARNING STATE: PRODUCTION-SHAPED, FUNCTIONALLY EMPTY

The Learning Engine exists, is wired, and is tested -- and it is
almost entirely hollow:

  * 2 of 3 extraction branches are permanently dead (GAP-03, GAP-04)
  * the only surviving branch emits a constant "project finished" note
  * confidence is a constant, so promotion is a tautology (GAP-06)
  * storage is RAM, so nothing survives restart (GAP-02)
  * nothing reads the output, so no behaviour can change (GAP-05)
  * the security boundary is never called (evaluate_learning_proposal:
    0 production callers)

This is GOOD NEWS for Phase 19. There is no entrenched learning behaviour to
preserve and no partially-authoritative learning machinery to unwind. The
honest reading is that AutoForge has an *experience-capture stub*, not a
learning system. Phase 19 starts from a clean slate with a certified
security platform already in place.

The load-bearing assets to REUSE are: the guardrails boundary
(evaluate_learning_proposal), the artifacts versioning/rollback substrate,
the deterministic EvaluationEngine, the completion gate, and the existing
authorization/HITL/audit machinery.
```

---
              |  * no guardrails call (evaluate_learning_        |
              |    proposal has ZERO production callers)         |
              |  * no audit record written                      |
              +--------------------------------------------------+
```

**Graph verdict: the learning path is a closed loop that terminates in RAM.**
It writes and nothing reads. It never crosses a security boundary because it
never reaches one.

---

## 4. Status Classification Summary

| # | Component | Status | Note |
|---|---|---|---|
| 1 | `EngineeringLearningEngine.reflect_and_learn` | **PRODUCTION** | Wired, tested, invoked every project |
| 2 | `ReusableLesson` | **TEST-ONLY** (as consumed type) | No production reader |
| 3 | `KernelMemoryEngineAdapter` | **PRODUCTION** | RAM only; isolation broken |
| 4 | `KernelKnowledgeEngineAdapter` | **PRODUCTION / STUB** | RAM list; real platform bypassed |
| 5 | `evaluate_learning_proposal` | **PRODUCTION-SURFACE, DEAD** | 0 production callers |
| 6 | `LEARNING_FORBIDDEN_CAPABILITIES` | **PRODUCTION** | Reachable only via #5 |
| 7 | `get_self_improvement_center` | **PRODUCTION / HARDCODED** | Fabricated counts |
| 8 | `get_engineering_experience` | **PRODUCTION / HARDCODED** | ADR-004 unimplemented |
| 9 | `packages/memory/` | **DEAD/EMPTY** | README only |
| 10 | `packages/learning/` | **NONEXISTENT** | Named in ROADMAP twice |
| 11 | `DefaultStrategicEngine` | **PRODUCTION / STATIC** | Template emitter; best target |
| 12 | `EvaluationEngine` / `parse_test_output` | **PRODUCTION** | F-01 closed; trusted |
| 13 | `AuditEngine` | **PRODUCTION / UNUSED BY LEARNING** | Gap |
| 14 | `DashboardManager` read models | **PRODUCTION / UNUSED BY LEARNING** | Gap |
| 15 | `SecurityPlatform` | **PRODUCTION / UNUSED BY LEARNING** | Gap |
| 16 | `ArtifactVersion`/`RollbackRecord` | **PRODUCTION / UNUSED BY LEARNING** | Reusable substrate |
| 17 | `TrustBoundary` | **PRODUCTION** | Must wrap all learning content |
| 18 | `knowledge_platform` fusion/trust | **DEAD/UNWIRED** for learning | Adapter bypasses it |
| 19 | Context engineering | **PRODUCTION / STATIC** | Legitimate target |
| 20 | `ModelRouterService` | **PRODUCTION / STATIC** | Legitimate target |

---
| Component | File | Classification |
|---|---|---|
| Context engineering | `packages/execution/.../context_builder.py:80` | **PRODUCTION** — reads memory + knowledge, routes through TrustBoundary. Legitimate learning *target* (context-selection strategy). |
| `TrustBoundary` | `packages/security/.../trust_boundary.py:122` | **PRODUCTION** — `segment()`, `wrap_rag_context()`, `redact_trust_from_compaction()`. Injection defence. |
| `ModelRouterService` | `packages/ai_infrastructure/.../router.py:100` | **PRODUCTION** — `route()`. Legitimate learning target (routing recommendation). |
| `ProjectScopedArtifactAccess` | `packages/artifacts/.../scoped_access.py:29` | **PRODUCTION** — the isolation primitive Phase 19 must reuse. |
| `ArtifactVersion` / `RollbackRecord` / `store_version` / `store_rollback` | `packages/artifacts/.../models.py:199`, `store.py:140` | **PRODUCTION** — a **ready-made** immutable-versioning + rollback substrate. Reuse, do not rebuild. |
| `CompletionModule` | `packages/kernel/.../completion.py:258` | **PRODUCTION** — deterministic validation authoritative over review (`finalize_project`, `:694`). |
| `EventHistoryStore` / `EventReader` | `packages/event_platform/.../persistence/` | **PRODUCTION** — correlation-aware event query. The substrate for ADR-004 experience projection. |
| `18H_OPTIMIZATION/*_benchmark.json` | `18H_OPTIMIZATION/` | **DEAD/ARCHIVAL** — historical experiment artifacts, not a harness. |
| `g3_transform_strategies.py`, `hybrid_strategy.py`, `retrieval_strategies.py` | modernization / knowledge_platform | **PRODUCTION but STATIC** — named strategies, no adaptive selection. |
| `Brain` | — | **DOES NOT EXIST.** No package, code, or untracked files. Out of scope. |

---
---

### 2.9 Deterministic evaluation (`EvaluationEngine`)

| Field | Value |
|---|---|
| File | `packages/execution/src/autoforge_execution/evaluation.py` |
| Key functions | `parse_test_output()` (`:121`), `_parse_pytest_summary()` (`:38`), `EvaluationEngine.evaluate_attempt()` (`:181`) |
| Status | **PRODUCTION** |
| Authority | Deterministic-first: "model confidence can NEVER override a deterministic failure" (module docstring) |
| F-01 status | **CLOSED.** The parser handles real unwrapped `pytest -q` output (`_PYTEST_OUTCOME_LABELS`; comment at `:47`: *"The previous implementation required an `=== … ===` wrapper that pytest never emits"*). Fixed by commit `61572c5`. |

The **strongest deterministic evidence source available to Phase 19**, and
trustworthy post-F-01.

---
| Class | `KernelKnowledgeEngineAdapter` |
| `promote()` | `:1019` — `self._promoted_learnings.append(learning)` then `logger.info(...)` |
| Persistence | **In-process list.** Lost on restart. |
| Status | **PRODUCTION** (wired) but **functionally a stub** |
| Reads | `query()` (`:1010`) scans `_promoted_learnings` by substring match |
| Real Knowledge Platform | `packages/knowledge_platform/.../core/knowledge_engine.py:346` has a genuine `promote()` returning a `KnowledgeItem` with a trust score — **but it is NOT the instance the Learning Engine uses.** The adapter is constructed with `knowledge_platform=None` (`composition_root.py:307`) and ignores it. |

The sophisticated knowledge promotion, trust scoring, and conflict/contradiction
machinery in `packages/knowledge_platform` (fusion, consensus, contradiction
detection, trust scoring) are **DEAD/UNWIRED** with respect to learning. The
Learning Engine writes into a Python list. See GAP-02, GAP-08.

---
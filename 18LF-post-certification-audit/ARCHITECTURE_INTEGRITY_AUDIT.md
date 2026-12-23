# 18-LF — ARCHITECTURE INTEGRITY AUDIT

**Gate:** 18LF-post-certification-audit
**Type:** READ-ONLY
**Date:** 2026-09-30
**Audited commit:** `f5d0741c3ab1b1504bfaf59419c95c5af7df03e6`

---

## 1. Canonical Production Path — Verified In Order

Each link traced in the committed source at `f5d0741`.

| # | Stage | Verified | Evidence |
|---|---|---|---|
| 1 | Request | ✅ | `autoforge_models` Request carries `configuration` |
| 2 | `Kernel.submit_request` | ✅ | `packages/kernel/src/autoforge_kernel/kernel.py` |
| 3 | Intent | ✅ | `DefaultIntentAnalyzer` (`composition_root.py:447`) |
| 4 | Strategic Engine | ✅ | `DefaultStrategicEngine()` (`composition_root.py:446`) |
| 5 | Executable Workflow | ✅ | `KernelWorkflowEngineAdapter` (`composition_root.py:433`) |
| 6 | O-2 `DefaultOrchestrationEngine` | ✅ | `composition_root.py:455` — production-authoritative |
| 7 | Capability routing | ✅ | `kernel_adapters.py:524-542` (new seam) |
| 8 | Commercial Engine / generic execution | ✅ | Routed branch vs. unchanged generic branch |
| 9 | Execution | ✅ | `ConcreteExecutionEngine` |
| 10 | `ArtifactPipeline` | ✅ | `autoforge_execution.artifacts.ArtifactPipeline` |
| 11 | `DurableArtifactCatalog` | ✅ | `packages/runtime` — **0 changes in `f5d0741`** |
| 12 | `PhysicalArtifactStore` | ✅ | `packages/artifacts` — **0 changes in `f5d0741`** |
| 13 | Deterministic validation | ✅ | `WorkspaceValidationPort` (18-LE) |
| 14 | Review | ✅ | `KernelReviewEngineAdapter` → `ConcreteReviewEngine` (unmodified) |
| 15 | Completion | ✅ | `DefaultCompletionModule.finalize_project` |
| 16 | Delivery/Export | ✅ | `packages/power_engines/delivery` — **0 changes** |

**No parallel production architecture was created.** 18-LE inserted routing as a
*branch inside* the existing O-2 execution adapter; it did not add a second orchestrator,
a second completion path, or a second review path.

---

## 2. O-1 / O-2 / O-3 Status — Unchanged by 18-L

| ID | Implementation | 18-L status | Verified |
|---|---|---|---|
| **O-1** | `autoforge_orchestration.OrchestrationEngine` | Real, certified, **still production-unwired** | ✅ `composition_root.py` still constructs only O-2. O-1 untouched. |
| **O-2** | `DefaultOrchestrationEngine` (kernel) | **Production-authoritative** | ✅ Constructed at `composition_root.py:455` |
| **O-3** | `apps/api/.../build_engine.AutonomousBuildEngine` | Parallel, **not promoted** | ✅ 18-LD forbade promotion; 18-LE obeyed — routing landed on O-2 only. |

Per ADR-019, O-2 is production-authoritative. **18-L respected this exactly.**

---

## 3. CRITICAL REGRESSION CHECK — Generic Engineering Path

Highest-risk regression from introducing capability routing.

**Source trace** (`kernel_adapters.py:515-556`):

```python
project_configuration: Dict[str, Any] = {}
if self._router is not None:
    project_configuration = await self._project_configuration(project_id)
    capability, capability_source = read_capability(loop_input, project_configuration)
    if capability:                                    # <-- ONLY if declared
        routed = await self._execute_commercial_loop(...)
        if routed is not None:
            return routed

# ↓↓↓ generic path — reached whenever capability is None ↓↓↓
worker_map = {"research": ..., "coding": ..., "qa": ...}
worker_type = worker_map.get(loop_type, WorkerType.CODING)
```

| Requirement | Result | Evidence |
|---|---|---|
| No capability → not routed accidentally | ✅ | Guard is `if capability:` — `None`/`""`/unknown all fall through |
| Reaches generic `ExecutionEngine` | ✅ | Generic branch unchanged; `worker_map` intact |

---

## 4. Routing Placement — Fail-Closed Design

| Property | Verified | Evidence |
|---|---|---|
| Unknown capability is NOT guessed | ✅ | `normalize_capability` returns `None` for unknown |
| Unknown declared capability does NOT silently fall back to generic | ✅ | `UnknownCapabilityError` raised in `invoke()`; docstring: *"silently falling back to the generic engine would recreate BLOCKER A without any signal"* |
| Duplicate mappings | ✅ None | 5 canonical constants; aliases collapse via `_ALIASES` dict |
| Dead mappings | ✅ None | All 5 verified reachable (§5) |
| Unreachable engines | ✅ None | All 4 power engines + modernization reachable |
| Accidental default routing | ✅ None | No default capability; router returns `None` when nothing declared |

---

## 5. Routing Coverage — All Five Reachable

Verified from the committed `evidence/canonical_routing.json` **and** re-verified by
executing `test_capability_routing.py` (26 tests, all passed), including
`test_default_router_binds_all_five` — **PASSED**.

| Capability identifier | Engine class actually invoked | Reachable |
|---|---|---|
| `rag_knowledge` | `RAGKnowledgePowerEngine` | ✅ |
| `custom_ai_agent` | `CustomAIAgentPowerEngine` | ✅ |
| `ai_automation` | `AIAutomationPowerEngine` | ✅ |
| `code_migration` | `CodeMigrationPowerEngine` | ✅ |
| `legacy_modernization` | `ModernizationPipeline` | ✅ |

Engine imports are **deferred inside factories** (`build_default_router`), so importing
`autoforge_composition` does not eagerly pull in engine packages — preserving ADR-002
dependency direction.

---

## 6. Configuration Flow Contract

```
Request.configuration
  → Project.metadata["configuration"]
    → ProjectState.configuration   (durable runtime state)
      → runtime_facade.get_project_state(project_id)
        → KernelExecutionEngineAdapter._project_configuration()   [awaited]
          → read_capability(loop_input, project_configuration)
            → capability identity → routing
```

The adapter awaits the async reader (`inspect.isawaitable(state)` → `await state`) — the
same D-8b class of fix applied to the validation port. Both consumers read the *same*
durable state, so they cannot disagree.

**Precedence is deterministic and tested:** `loop_input` beats `project_configuration`
(`test_loop_input_takes_precedence` — PASSED).

---

## 7. Verdict

**CANONICAL ARCHITECTURE: INTACT**

- Single production architecture; no parallel path created.
- O-1/O-2/O-3 roles unchanged; routing landed on O-2 per ADR-019.
- Generic engineering path verified non-regressed by execution.
- Routing is fail-closed with no silent fallback.

| Normal engineering behaviour retained | ✅ | Only `TaskDefinition.description` now populated (`DEF-18L-04`) — strictly additive |
| Artifact/validation/review/completion semantics retained | ✅ | Unchanged code path |

**Executed proof:** `test_no_capability_uses_the_generic_engine_unchanged`
(`test_capability_routing.py:186`) — **PASSED**;
`test_no_capability_resolves_to_none` — **PASSED**.

**Verdict: NO GENERIC-ENGINEERING REGRESSION.**

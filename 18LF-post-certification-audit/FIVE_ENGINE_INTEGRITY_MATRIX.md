# 18-LF — FIVE COMMERCIAL ENGINE INTEGRITY MATRIX

**Gate:** 18LF-post-certification-audit
**Type:** READ-ONLY
**Date:** 2026-09-30
**Audited commit:** `f5d0741c3ab1b1504bfaf59419c95c5af7df03e6`

---

## 1. The Two-Dimension Distinction (Preserved)

| Dimension | Meaning | 18-LF result |
|---|---|---|
| **ENGINE IMPLEMENTATION** | Does the engine work on its own, per its own contract? | **PASS** (all 5) |
| **CANONICAL INTEGRATION** | Is it reachable from the canonical O-2 production path? | **PASS** (all 5) |

**18-LE did not rewrite any engine.** `git show --name-only f5d0741` contains
**zero** files under `packages/power_engines/`.

---

## 2. Per-Engine Integrity

### 2.1 RAG Knowledge / RAG Pipeline
| Aspect | Value |
|---|---|
| Implementation | `packages/power_engines/src/autoforge_power_engines/rag/engine.py` |
| Public contract | `RAGKnowledgePowerEngine.execute_lifecycle(spec, auto_approve_safe_risks=…)` |
| Certification tests | `packages/power_engines/tests/` — part of 123 passed |
| Canonical routing entry | capability `rag_knowledge` → `build_default_router._rag()` |
| Engine invocation | `engine.execute_lifecycle(CustomerProjectSpecification)` |
| Output contract | `delivery_dir`, `stages_executed`, `repair_count`, `verification_scorecard`, `summary_report` |
| Validation behaviour | `grounding_score`, `real_inference`, `syntax_valid`, `tests_passed`, `tests_run` |
| Modified by 18-L? | **NO** |

### 2.2 Custom AI Agent
| Aspect | Value |
|---|---|
| Implementation | `power_engines/agent/engine.py` |
| Certification tests | part of 123 passed |
| Canonical routing entry | `custom_ai_agent` → `_agent()` |
| Invocation | base spec (`CustomerProjectSpecification`) |
| Validation behaviour | `defects_count`, `passed`, `proprietary_violations` |
| Observed | Full 11-stage lifecycle INTAKE → … → DELIVER; 4 durable artifacts, all committed |
| Modified by 18-L? | **NO** |

### 2.3 AI Automation
| Aspect | Value |
|---|---|
| Implementation | `power_engines/automation/engine.py` |
| Certification tests | part of 123 passed |
| Canonical routing entry | `ai_automation` → `_automation()` |
| Invocation | **typed spec** (`automation/spec.py`) — engine rejects base spec *by design* |
| Validation behaviour | `defects_count`, `passed`, `proprietary_violations` |
| Adaptation | Typed spec built at the **routing boundary** (`_build_automation_spec`); engine NOT modified |
| Modified by 18-L? | **NO** |

### 2.4 Code Migration & Refactoring
| Aspect | Value |
|---|---|
| Implementation | `power_engines/migration/engine.py` |
| Certification tests | part of 123 passed |
| Canonical routing entry | `code_migration` → `_migration()` |
| Invocation | **typed spec** + real source path — rejects base spec *by design* |
| Validation behaviour | `passed`, `failed`, `inconclusive`, `total` |
| Adaptation | `_build_migration_spec()` at the routing boundary |
| Modified by 18-L? | **NO** |

### 2.5 Legacy Modernization
| Aspect | Value |
|---|---|
| Implementation | `packages/modernization/src/autoforge_modernization/pipeline.py` |
| Public contract | `ModernizationPipeline().run(...)` — kept its own signature |
| Certification tests | `packages/modernization/tests/` — **383 passed, 59 skipped** |
| Canonical routing entry | `legacy_modernization` → `_modernization()` |
| Invocation | Sync engine bridged via `asyncio.to_thread`, real G.2 reconnaissance |
| Validation behaviour | `pipeline_status`, `real_source`, `transformation_records`, `units_transformed`, `units_failed`, `wave_count`, `gate_decisions`, `analysis_present` |
| Modified by 18-L? | **Only `pipeline.py`, by 18-LR's B-2 repair** — documented, pre-18-LE, and a *defect repair*, not an engine rewrite. 18-LE changed no modernization file. |

---

## 3. Engine-Implementation Non-Regression — Executed

| Suite | Result | Certification status |
|---|---|---|
| `packages/power_engines/tests/` | **123 passed, 3 skipped, 1 environmental** | **PASS** (matches 18-LE exactly) |
| `packages/modernization/tests/` | **383 passed, 59 skipped** | **PASS** (matches 18-LE exactly) |
| `test_18lr_b2_real_source_transformation.py` | part of the above; real COBOL/JCL | **PASS** |
| G.3 real-source + B-2 (91 tests, per 18-LE) | included in modernization run | **PASS** |

The single failure is the **environmental 8080 collision**, independently proven by
`lsof` (see `CERTIFICATION_CHAIN_AUDIT.md` §4.1).

---

## 4. Canonical Integration — All Five Reachable

Verified by executing `test_capability_routing.py` (**26 passed**) including
`test_default_router_binds_all_five` — **PASSED**.

| Engine | Capability identifier | Resolved from | Routed | Output | Durable artifacts |
|---|---|---|---|---|---|
| RAG | `rag_knowledge` | `project_configuration` | ✅ | delivery | ✅ committed |
| Agent | `custom_ai_agent` | `project_configuration` | ✅ | 4 files | ✅ 4 committed |
| Automation | `ai_automation` | `project_configuration` | ✅ | delivery | ✅ committed |
| Migration | `code_migration` | `project_configuration` | ✅ | delivery | ✅ committed |
| Modernization | `legacy_modernization` | `project_configuration` | ✅ | n/a (transform) | ✅ committed |

---

## 5. No Synthetic Placeholder in the Certified Modernization Path

**Independently verified in source** (`capability_router.py:498-506`):

```python
source_root = (project_configuration.get("legacy_source_root")
               or project_configuration.get("source_root"))
if not source_root:
    raise ValueError(
        "legacy_modernization requires a real legacy source root "
        "('legacy_source_root'); refusing to synthesise a placeholder."
    )
```

The router **refuses** to fabricate source. Real reconnaissance runs via
`run_reconnaissance(str(source_root))` and real bytes feed the transformation engine.
**B-2 cannot regress through the routing adapter.**

---

## 6. Duplicate / Dead / Unreachable Check

| Check | Result |
|---|---|
| Duplicate capability→engine mappings | ✅ None — 5 constants, aliases collapse via `_ALIASES` |
| Dead mappings (declared but unreachable) | ✅ None — all 5 resolve |
| Unreachable engines | ✅ None |
| Double authority (engine + router both validating) | ✅ None — router publishes the engine's own scorecard through the existing `ArtifactPipeline` rather than creating a second validator |

---

## 7. Verdict

**FIVE COMMERCIAL ENGINES: INTACT AND ALL FIVE CANONICALLY REACHABLE**

- ENGINE IMPLEMENTATION = **PASS** (5/5)
- CANONICAL INTEGRATION = **PASS** (5/5)
- **18-LE modified zero engine implementation files.** The only engine-adjacent change
  is 18-LR's documented B-2 repair in `modernization/pipeline.py`.
- No duplicate, dead, unreachable, or default-fallback mapping exists.


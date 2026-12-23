# AutoForge Step 4: Reproducible Invalidation & Confidence POC Report

**Date:** 2026-12-23  
**Authority Model:** `mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B`  
**Local MLX Endpoint:** `http://127.0.0.1:19801/v1`  
**Runner Script:** [`run_poc.py`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/experiments/step4_invalidation_confidence_poc/run_poc.py)  
**Machine-Readable Artifacts:** [`results_summary.json`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/experiments/step4_invalidation_confidence_poc/results_summary.json), [`worker_results.csv`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/experiments/step4_invalidation_confidence_poc/worker_results.csv)

---

## 1. Executive Assessment

| # | Capability | Rating | Evidence Summary |
|---|---|---|---|
| 1 | Dependency tracking | **PASS** | `WorkforceDispatcher.dispatch_task` automatically recorded direct (`assumptions`, `configs`) and transitive (`upstream_outputs`) edges in `ExecutionDependencyGraph` (82–83 edges per run). |
| 2 | Targeted invalidation | **PASS** | `InvalidationCoordinator.invalidate_entity("assumption:auth_protocol_v1")` delivered 8 notices to the 8 affected tasks and 0 notices to the 15 unaffected tasks across all 3 runs; duplicate and stale (`sequence_version=0`) events were ignored. |
| 3 | 23-worker logical routing | **PASS** | All 23 `WORKER_REGISTRY` profiles were routed and dispatched with distinct `task_id`s through `WorkforceDispatcher` and `CapacityAwareRouter` (`ModelCapacityManager(max_concurrency=2)`). |
| 4 | Unaffected worker preservation | **PASS** | All 15 unaffected workers received 0 invalidation notices, had 0 `stale_entities`, had no `stale_dependencies` metadata injected, and were never restarted or interrupted (`interrupted=False`). |
| 5 | In-flight cleanup | **PASS** | `len(coord._in_flight) == 0` after all 23 tasks completed in all 3 runs, including Runs 1 and 2 where `task_21_frontend_engineer` raised a `RuntimeError` during `generate_implementation`. |
| 6 | Active worker response to invalidation | **FAIL** | **Honest Limitation:** `InvalidationCoordinator` delivers `TargetedInvalidationNotice` to `InFlightWorkHandle.notices` and marks `context.metadata["stale_dependencies"]`, but neither `WorkforceWorker.execute_task` nor `EngineeringLoop.run` reads `stale_dependencies` or `notices` during execution, and `WorkforceDispatcher.dispatch_task` does not register `checkpoint_callback` or `refresh_callback`. No mid-execution context refresh occurs. |
| 7 | Evidence-grounded diagnosis | **PASS** | `FailureDiagnoser` (backed by live KAT 18B) diagnosed `ZeroDivisionError` in `calc.py` (`SUPPORTED`, score `0.95`, `repair_blocked=False`); `evaluate_diagnosis_against_evidence` accurately classified `SUPPORTED`, `CONTRADICTED`, `INSUFFICIENT_EVIDENCE`, and `REPEATED_FAILURE` (`PARTIALLY_SUPPORTED`). |
| 8 | Unsafe repair prevention | **PASS** | `check_repair_proposal_safety` blocked `CONTRADICTED`, `INSUFFICIENT_EVIDENCE`, and identical `REPEATED_FAILURE` proposals; `EngineeringLoop` blocked `generate_repair` when `diagnosis.repair_blocked=True` and permitted it when `False`. |
| 9 | Three-run reproducibility | **PASS** | 3 identical runs (`run_1_e8c114e0`, `run_2_b2fc643c`, `run_3_92d086f6`) produced identical dependency impact sets (8 affected, 15 unaffected), notice counts (8/0), cleanup (`True`), propagation checks, and confidence classifications. |
| 10 | Regression safety | **PASS** | 51/51 tests passed across all 8 regression suites (`0.63s`); MLX server was cleanly stopped after the experiment, restoring its pre-experiment stopped state. |

---

## 2. Phase 1 — Preflight & Runtime Configuration

- **Git Branch:** `main...origin/main` (existing workspace modifications preserved untouched).
- **Pre-Experiment MLX State:** Stopped (`http://127.0.0.1:19801/v1/models` unreachable).
- **Server Lifecycle Start:** Started via `.venv/bin/python scripts/mlx_authority_server.py start` (`pid=51164`, `--decode-concurrency 2`, `--prompt-concurrency 1`).
- **Endpoint Verification (`GET /v1/models`):** Healthy, 8 models listed, primary model confirmed as `mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B`.
- **Runtime Wiring:**
  - `build_ai_infrastructure(include_workforce_models=True, bind_adapters=True, local_runtime_base_url="http://127.0.0.1:19801/v1")`
  - `ModelCapacityManager._max_concurrency = 2` (enforces `<= 2` concurrent MLX inference requests).
  - `LocalRuntimeProviderAdapter` maps logical workforce model IDs (`mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B`, `ornith-9b`, `qwen2.5-coder-7b`) on the wire to `AUTOFORGE_AUTHORITY_MODEL = "mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B"`.
  - `build_execution_engine(..., max_concurrent_workers=4)` injects `engine.dependency_graph` and `engine.invalidation_coordinator` into `WorkforceDispatcher`.

---

## 3. Exact Commands Executed

```bash
# Phase 1: Preflight & MLX Server Start
.venv/bin/python scripts/mlx_authority_server.py start
curl -s http://127.0.0.1:19801/v1/models

# Phases 2-5: 3-Run Reproducible POC Experiment
.venv/bin/python experiments/step4_invalidation_confidence_poc/run_poc.py

# Phase 6: Stop MLX Server (restore original stopped state) & Run Regressions
.venv/bin/python scripts/mlx_authority_server.py stop
.venv/bin/python scripts/mlx_authority_server.py status
.venv/bin/python -m pytest \
  packages/workforce/tests/test_dispatcher_invalidation_lifecycle.py \
  packages/execution/tests/test_dependency_invalidation_confidence_certification.py \
  packages/execution/tests/test_repair_evidence_and_verification.py \
  packages/execution/tests/test_diagnostic_evidence_preservation.py \
  packages/execution/tests/test_phase21_batch4_metadata_and_cancel.py \
  packages/workforce/tests/test_23_worker_ai_workforce_architecture.py \
  packages/workforce/tests/test_real_runtime_integration.py \
  packages/composition/tests/test_ai_infrastructure_integration.py \
  -v
```

---

## 4. Phase 2 & 3 — 23-Worker Dependency & Targeted Invalidation Results

### Methodology
- All **23** registered worker profiles in `WORKER_REGISTRY` were assigned distinct task IDs (`task_01_*` through `task_23_*`) and dispatched via `WorkforceDispatcher.dispatch_task` with `LoopConfig(max_iterations=1, stop_on_first_pass=True)`.
- **8 Affected Workers:**
  - **6 Direct Dependents** (`assumptions=["auth_protocol_v1"]`): `task_02_architecture_engineer`, `task_04_backend_engineer`, `task_09_qa_engineer`, `task_15_legacy_integration_engineer`, `task_20_security_engineer`, `task_21_frontend_engineer`.
  - **2 Transitive Dependents** (`upstream_outputs={"task_04_backend_engineer": "backend_contract_v1"}`): `task_17_dependency_impact_analyst`, `task_19_migration_engineer`.
- **15 Unaffected Workers** (`assumptions=["logging_format_v1"]`, `configs=["metrics_interval_60s"]`).
- **In-Flight Timing:** Batch A (tasks `01`–`19`) ran first under `Semaphore(4)` and `ModelCapacityManager(max_concurrency=2)`. Batch B (`task_20_security_engineer`, `task_21_frontend_engineer`, `task_22_documentation_engineer`, `task_23_ui_designer`) was then launched concurrently. Once all 4 Batch B handles were confirmed active in `InvalidationCoordinator._in_flight`, `coord.invalidate_entity("assumption:auth_protocol_v1", reason="OAuth2 token signing rotated to EdDSA v2", ...)` was triggered.

### In-Flight Handle State Immediately After Invalidation (Identical Across All 3 Runs)

| Task ID | Expected | `notices_count` | `stale_entities` | `context.metadata["stale_dependencies"]` | `interrupted` |
|---|---|---|---|---|---|
| `task_20_security_engineer` | Affected | `1` | `["assumption:auth_protocol_v1"]` | `["assumption:auth_protocol_v1"]` | `False` |
| `task_21_frontend_engineer` | Affected | `1` | `["assumption:auth_protocol_v1"]` | `["assumption:auth_protocol_v1"]` | `False` |
| `task_22_documentation_engineer` | Unaffected | `0` | `[]` | `[]` | `False` |
| `task_23_ui_designer` | Unaffected | `0` | `[]` | `[]` | `False` |

### Propagation & Idempotency Checks (Identical Across All 3 Runs)
- **Primary `EntityInvalidated` Event:** `entity_id="assumption:auth_protocol_v1"`, `previous_version=1`, `new_version=2`, `sequence_version=2`.
- **Duplicate Event (`handle_invalidation_event(ev1)`):** Ignored (`None` returned) in all 3 runs.
- **Stale / Out-of-Order Event (`sequence_version=0`):** Ignored (`None` returned) in all 3 runs.
- **Canonical Bus Events:** `3` events emitted per run (`1` `EntityInvalidated` + `2` `ContextRefreshed` for the 2 in-flight affected tasks).

### Critical Distinction: Notice Delivery (A) vs. Active Worker Consumption (B)
- **Demonstrated (A):** `InvalidationCoordinator` accurately delivered `TargetedInvalidationNotice` to affected `InFlightWorkHandle.notices` and `context.metadata["stale_dependencies"]`, and emitted `ContextRefreshed` on `CanonicalEventBus`.
- **Not Implemented / Not Demonstrated (B):** Inspection of [`workers.py`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/workforce/src/autoforge_workforce/workers.py), [`loop.py`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/execution/src/autoforge_execution/loop.py), and [`dispatch.py`](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/workforce/src/autoforge_workforce/dispatch.py) confirms:
  1. `WorkforceDispatcher.dispatch_task` calls `register_in_flight(task_id, worker_id, context)` without passing `checkpoint_callback` or `refresh_callback`.
  2. `WorkforceWorker.execute_task` and `EngineeringLoop.run` never read `context.metadata.get("stale_dependencies")` or `InFlightWorkHandle.notices`.
  3. Consequently, in-flight affected workers receive the stale-context marker passively but continue executing their original plan/implementation without mid-execution context refresh, re-planning, or interruption.

---

## 5. Phase 4 — Confidence & Diagnosis Results

### Live KAT 18B `FailureDiagnoser` Execution (Real `ZeroDivisionError` in `calc.py`)
- **Run 1:** `9214.06 ms` | `SUPPORTED` | score `0.95` | `repair_blocked=False` | `affected_files=["calc.py"]`
- **Run 2:** `SUPPORTED` | score `0.95` | `repair_blocked=False` | `affected_files=["calc.py"]`
- **Run 3:** `8453.88 ms` | `SUPPORTED` | score `0.95` | `repair_blocked=False` | `affected_files=["calc.py"]`

### Controlled Evidence-Validation & `EngineeringLoop` Gating (Identical Across All 3 Runs)

| Case | `DiagnosisConfidenceStatus` | Score | `repair_blocked` | `check_repair_proposal_safety` | `EngineeringLoop` Permitted Repair |
|---|---|---|---|---|---|
| `SUPPORTED` | `SUPPORTED` | `0.90` | `False` | `True` (passed) | `True` (`generate_repair` called) |
| `CONTRADICTED` | `CONTRADICTED` | `0.25` | `True` | `False` (blocked) | `False` (`generate_repair` NOT called) |
| `INSUFFICIENT_EVIDENCE` | `INSUFFICIENT_EVIDENCE` | `0.30` | `True` | `False` (blocked) | `False` (`generate_repair` NOT called) |
| `REPEATED_FAILURE` | `PARTIALLY_SUPPORTED` | `0.45` | `False` | `False` (blocked: identical edit) | N/A (blocked by `check_repair_proposal_safety`) |

---

## 6. Phase 5 — Three-Run Reproducibility Comparison

| Metric | Run 1 (`run_1_e8c114e0`) | Run 2 (`run_2_b2fc643c`) | Run 3 (`run_3_92d086f6`) |
|---|---|---|---|
| Total Duration | `124.12s` | `118.26s` | `123.00s` |
| Inference Calls | `24` | `24` | `24` |
| Inference Latency (min / avg / max ms) | `5175.24 / 17609.51 / 22399.78` | `4464.21 / 15516.68 / 20713.19` | `8453.56 / 17116.55 / 21090.52` |
| Total Graph Edges | `82` | `82` | `83` |
| Affected Tasks Identified | `8` | `8` | `8` |
| Affected Notices Delivered | `8` | `8` | `8` |
| Unaffected Notices Delivered | `0` | `0` | `0` |
| Duplicate / Stale Events Ignored | `True / True` | `True / True` | `True / True` |
| All Handles Cleaned Up | `True` | `True` | `True` |
| Worker LLM Format Errors | `1` (`task_21_frontend_engineer`) | `1` (`task_21_frontend_engineer`) | `0` |

Note on `task_21_frontend_engineer` in Runs 1 & 2: KAT 18B returned a response that failed `generate_implementation` JSON edit extraction (`RuntimeError: AI implementation generation failed or was not configured for task 'POC frontend_engineer'`). `WorkforceDispatcher` still cleaned up `task_21_frontend_engineer`'s in-flight handle via its `finally` block (`all_handles_cleaned_up=True`).

---

## 7. Phase 6 — Regression Test Results & Cleanup

- **Pytest Suites:** `51 passed, 102 warnings in 0.63s` across:
  - `test_dispatcher_invalidation_lifecycle.py` (3 passed)
  - `test_dependency_invalidation_confidence_certification.py` (8 passed)
  - `test_repair_evidence_and_verification.py` (3 passed)
  - `test_diagnostic_evidence_preservation.py` (15 passed)
  - `test_phase21_batch4_metadata_and_cancel.py` (3 passed)
  - `test_23_worker_ai_workforce_architecture.py` (11 passed)
  - `test_real_runtime_integration.py` (1 passed)
  - `test_ai_infrastructure_integration.py` (7 passed)
- **MLX Server State:** Stopped cleanly (`pid=51164` terminated; `status` reports `pid=null, healthy=false`), matching pre-experiment state.

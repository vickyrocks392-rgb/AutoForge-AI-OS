# PHASE 21 — M1a/M1b LIVE INFERENCE VERIFICATION & RECERTIFICATION REPORT

**Date:** December 4, 2026  
**Repository:** `AutoForge-AI-OS`  
**Branch / HEAD:** `main` @ `617fc8589e025b9fe0053b7d36d44ccf2b7a931f`  
**Mode:** Verification-only recertification (zero production code modifications performed; MLX treated strictly as ATTACH-ONLY)  
**Authoritative Spec:** [PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md](PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md), `docs/phase21/PHASE_21_ACCEPTANCE_CONTRACTS.md` *(local-only spec; not included in public synchronization)*

---

## 1. Executive Summary & Final Certification Decision

### Final Disposition: **`FAIL` (M1a/M1b Live Integration Blocked by 4 Verified Defects)**
**M2 Authorization:** **NOT GRANTED** (waiting on owner authorization to remediate the verified defects and re-verify live E2E)

| Assessment Question (Section 9) | Verdict | Summary |
|---|---|---|
| 1. Is the MLX endpoint operational? | **PASS** | `http://127.0.0.1:19801/v1` (`mlx-lm` `0.31.3` / `mlx` `0.32.2`) is live and serves `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`. |
| 2. Does AutoForge invoke the local model through its authorized provider abstraction? | **CONDITIONAL / PARTIAL** | `OpenAICompatibleProviderAdapter.execute()` and `LocalRuntimeProviderAdapter.execute()` succeed against `:19801` and emit telemetry when a sink is directly attached; error/timeout/no-fallback checks pass. **Defect 4:** `list_installed_models()` / `check_health()` fail (`[]` / `False`) because `_sync_request` sends `POST /v1/models` instead of `GET /v1/models` (`404 Not Found`). |
| 3. Does inference complete through the canonical orchestration path? | **FAIL** | **Defect 1:** Full API path (`POST /api/intent/execute` -> `AutoForgeApiService.execute_intent_pipeline_async()` -> `Kernel.submit_request()`) crashes immediately on every unmocked run serializing `CancellationToken` into SQLite `runtime_state.db`. Direct `Kernel.submit_request()` -> `DefaultOrchestrationEngine` -> `ExecutionEngine` (bypassing `CancellationToken` in `Request.configuration`, with `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1`) ran 24 real MLX calls, **but** telemetry failed (**Defects 2 & 3**). |
| 4. Are M1a acceptance criteria satisfied? | **CONDITIONAL / PARTIAL** | Durable journal (`UiEventStore`, `JournalWriterThread`, WAL, fault injection, fsync, crash reconciliation, secret redaction) and `PowerEngine` lifting pass. Live canonical `mlx_inference` telemetry (`AC-21-08`) **FAILS** due to **Defects 2 & 3**. |
| 5. Are M1b acceptance criteria satisfied? | **FAIL** | Unit/mocked M1b tests, live Uvicorn HTTP+SSE replay equivalence, and security controls pass, **but** unmocked live `POST /api/intent/execute` -> Kernel fails 100% due to **Defect 1**. |
| 6. Are all required regression suites passing? | **PASS** | 528 unique tests pass (84 API + 228 events + 160 kernel + 56 event_platform; Gate F's 6 tests are included in the 84 API tests). `ai_infrastructure/tests/` also passes (97/97). |
| 7. Are there unresolved architectural/production-readiness issues? | **YES (4 Defects)** | Listed in Section 5 below. |
| 8. Is Phase 21 M1a/M1b ready for owner acceptance? | **NO (`FAIL`)** | Owner authorization is required to fix Defects 1–4 and rerun live M1a/M1b E2E certification. |

---

## 2. Evidence Provenance & Git Integrity

- **Working Tree at Audit Start:** Preserved pre-existing uncommitted modification (`docs/reports/PHASE_20D_FINAL_INDEPENDENT_EVIDENCE_AUDIT.md`) and pre-existing untracked files/directories; zero production files modified during this verification campaign.
- **Provenance Distinction:**
  - *Owner-Provided Pre-Audit Evidence:* MLX-LM `0.31.3` launched manually on `127.0.0.1:19801`; `GET /v1/models` and `POST /v1/chat/completions` (`AUTOFORGE_MLX_ONLINE`, `finish_reason: stop`, `completion_tokens: 10`) succeeded prior to this session.
  - *Newly Reproduced Live Evidence:* All HTTP probes, provider abstraction runs, error/timeout injections, canonical `Kernel -> O-2 -> MLX` probe, `ai_automation` PowerEngine run, Uvicorn HTTP+SSE replay equivalence, security checks, and journal fault injections were executed live in this session.
  - *Historical vs. Newly Executed Regression Evidence:* Historical counts in [PHASE_21_M1A_M1B_FINAL_CLOSURE_AUDIT.md](PHASE_21_M1A_M1B_FINAL_CLOSURE_AUDIT.md) were **not** assumed; all 5 targeted suites plus `ai_infrastructure` and `execution` were freshly re-executed.

---

## 3. Live MLX & Canonical Integration Verification (Section 5.A)

### 3.1 Endpoint & Model Availability Probe
- **Command:** `curl -sS -m 5 http://127.0.0.1:19801/v1/models`
- **Observed Output:** HTTP `200 OK`, returning JSON list containing `"mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2"` (and `"<local-model-cache>/step13_7/models/qwen3_coder_30b_dwq_v2"`).
- **Status:** **PASS**

### 3.2 Provider Abstraction Direct Execution (`OpenAICompatibleProviderAdapter` & `LocalRuntimeProviderAdapter`)
- **Test 1 (`OpenAICompatibleProviderAdapter`):** Executed `adapter.execute()` against `http://127.0.0.1:19801/v1` with `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` (`max_tokens=16`, `temperature=0.0`, `execution_id="exec-live-cert-1"`).
  - **Result:** Returned `content="AUTOFORGE_MLX_LIVE_OK"`, `finish_reason="stop"`, `input_tokens=25`, `output_tokens=11`, `total_tokens=36`, `tokens_per_second=5.57`, `duration_ms=1975.24`, `system_fingerprint="0.31.3-0.32.2-macOS-27.0-arm64-arm-64bit-applegpu_g18g"`.
  - **Telemetry & Lifting:** With explicit `telemetry_sink`, captured `started` and `completed` `mlx_inference` events (`invocation_id="mlx-17942cfdba0f"`, `http_status=200`, `response_hash="79d383790c0bb195"`). `_lift_engine_or_telemetry_event()` lifted both into `execution.started` and `execution.completed` `BaseEvent`s (`source_subsystem="AIInfrastructure"`).
  - **Health / Discovery Probe Failure (Defect 4):** On the same live adapter, `await adapter.list_installed_models()` returned `[]` and `await adapter.check_health()` returned `False`. Sending `POST http://127.0.0.1:19801/v1/models` manually confirmed `HTTP 404 Not Found`.
- **Test 2 (`LocalRuntimeProviderAdapter` with `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1`):** Executed with `provider_id="local-m1"`, `model_id="qwen2.5-coder-7b"`.
  - **Result:** Resolved model tag `qwen2.5-coder-7b -> mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`, returned `'OK'` (`input_tokens=12`, `output_tokens=2`, `total_tokens=14`).
  - **Configuration Note:** Without `AUTOFORGE_LOCAL_RUNTIME_URL`, `LocalRuntimeProviderAdapter` defaults to `http://127.0.0.1:8080/v1` (`local_runtime.py:41`).

### 3.3 Provider Errors, Timeouts & No-Fallback Verification
- **Invalid Model (`nonexistent-model-xyz-999` against live `:19801`):** Raised `ModelUnavailableError` (`http_status=404`), emitted failed `mlx_inference` telemetry (`outcome="failed"`, `prompt_tokens=None`, `completion_tokens=None`). — **PASS**
- **Timeout (`timeout_seconds=0.01` against live `:19801`):** Raised `ExecutionTimeoutError`, emitted `mlx_inference` telemetry (`outcome="timeout"`, `http_status=None`). — **PASS**
- **Unreachable Endpoint (`http://127.0.0.1:19999/v1`):** Raised `ProviderUnavailableError` (`Connection refused`), emitted `mlx_inference` telemetry (`outcome="failed"`). — **PASS**
- **No Unauthorized Fallback (`AIInfrastructureAdapter` on `task_type="backend_engineer"`):** Propagated `ProviderUnavailableError` without invoking deterministic fallback templates. — **PASS**

### 3.4 Canonical Execution Path End-to-End Probes
1. **API Ingress (`POST /api/intent/execute` -> `AutoForgeApiService.execute_intent_pipeline_async()` -> `Kernel.submit_request()`):**
   - **Command:** `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1 AUTOFORGE_API_KEY=test-secret-key-m1b .venv/bin/python ...` via `TestClient(create_app(service=svc, ...))` and direct `await svc.execute_intent_pipeline_async(...)`.
   - **Observed Result:** HTTP returned `202 Accepted` (`exec-int-862bc591`), then immediately transitioned to `FAILED` (`snapshot_seq=2`, `mlx_calls_count=0`). Direct call returned:
     `Execution failed: Failed to serialise project state: Unable to serialize unknown type: <class 'autoforge_api.cancellation.CancellationToken'>`
     Journal contained only `project.created` (`seq=1`) and `project.failed` (`seq=2`).
   - **Adapter Inspection on `svc`:** All bound adapters in `svc.system.execution_engine._ai._executor` (`local-hp`, `local-m1`, `openai-compatible`) had `telemetry_sink=None` (**Defect 2**).
   - **Status:** **FAIL** (**Defect 1** & **Defect 2**)
2. **Diagnostic Downstream Probe (`build_autoforge_system()` -> `Kernel.submit_request()` -> `DefaultOrchestrationEngine`, omitting `CancellationToken` from `Request.configuration`):**
   - **Observed Result:** Executed `DefaultOrchestrationEngine` loops against live MLX (`local-m1` -> `http://127.0.0.1:19801/v1`), recording `AI execution history len: 24` (e.g., `resolved_tag='mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2'`, `input_tokens=513`, `output_tokens=350`, `tokens_per_second=56.65`, `latency_ms=6178.09`); coding loop hit `Bounded remediation budget exhausted (2 attempts, max=2)` and returned `status='created'`. Zero `mlx_inference` events reached `CanonicalEventBus` (**Defects 2 & 3**).
   - **Status:** **PARTIAL (Model reachable via O-2, Telemetry & API integration FAIL)**
3. **Diagnostic Commercial PowerEngine Probe (`build_autoforge_system()` -> `Kernel.submit_request()` with `capability="ai_automation"`):**
   - **Observed Result:** Routed through `CommercialCapabilityRouter` -> `AIAutomationPowerEngine`; journaled **134 events** in `ui_events.db` including `execution.started` (`POWER_ENGINE_STARTED`), `task.started`/`task.completed` (`STAGE_INTAKE_*`, `STAGE_UNDERSTAND_ANALYZE_*`, `STAGE_PLAN_*`), preserving `execution_id`, `project_id`, `correlation_id`, and `source_subsystem="PowerEngine"`. `exec_status` finished `'failed'`.
   - **Status:** **PASS (for PowerEngine event lifting & journal sequencing)**

---

## 4. M1a / M1b Direct Fault-Injection, SSE & Security Verification (Sections 5.B & 5.C)

| Check | Execution Procedure | Observed Result | Status |
|---|---|---|---|
| **Writer-thread death** | Enqueued `None` sentinel to exit `JournalWriterThread`, joined thread, enqueued critical `project.finished` | `accepted=False`, `writer_alive=False`, `observability_degraded=True`, `journal_degraded.json` created, `on_critical_failure` fired (`exec-dead`) | **PASS** |
| **Critical queue overflow (`QueueFull`)** | Held `BEGIN IMMEDIATE` SQLite lock on `ui_events.db`, filled `queue_maxsize=2`, enqueued `project.finished` | `accepted=False`, `observability_degraded=True`, `last_persistence_error="journal_queue_full (maxsize=2)"`, `on_critical_failure` fired (`exec-qfull`) | **PASS** |
| **Emergency sidecar failure (`OSError`)** | Patched `os.replace` to raise `OSError(28, "No space left on device")` during writer-thread failure | Logs `CRITICAL`, preserves `observability_degraded=True`, `missing_event_count=1`, `on_critical_failure` fired (`exec-sc-err`) | **PASS** |
| **Atomic sidecar file + dir `fsync`** | Spied `os.fsync` during `_atomic_write_json_with_dir_fsync()` | `fsync_count=2` (temp file fd + directory fd) | **PASS** |
| **3-concurrent `POST /api/intent/execute` + non-blocking `/status` (stubbed kernel)** | `TestClient` 3 sequential `202` posts + `/api/system/status` | `accept_ms=[1.17, 3.6, 3.64]` (`< 200ms`), `status_ms=2.79` (`< 50ms`), unique `execution_id`s | **PASS (with mocked kernel)** |
| **Live Uvicorn HTTP + SSE replay equivalence** | `create_server(host="127.0.0.1", port=0)` (`port=61460`), `urllib.request` snapshot at `W=3` + `Last-Event-ID: exec:3` | Replayed `['exec:4', 'exec:5']`, `Projection(W + >W) == Projection(full)` (`FINISHED`) | **PASS** |
| **Security: 11-directive CSP & no wildcard CORS** | `GET /` on `create_app()` | All 11 directives present, `X-Content-Type-Options=nosniff`, `X-Frame-Options=DENY`, no `Access-Control-Allow-Origin` | **PASS** |
| **Security: Auth `401`, Host/Origin `403`, `413` body, `400` JSON, `403` traversal** | Live `TestClient` checks across `/api/*` | Unauth `/api/projects`, `/api/events/stream`, `/api/executions/*/snapshot`, `/cancel`, `/intent/execute` -> `401`; foreign `Host` / `Origin` -> `403`; 11 MB body -> `413`; `{bad json` -> `400`; `../../etc/passwd` -> `403` | **PASS** |

---

## 5. Newly Executed Regression Test Summary (Section 5.D)

| Suite / Command | Result | Duration | Notes |
|---|---|---|---|
| `.venv/bin/pytest apps/api/tests/ -v --tb=short` | **84 passed, 0 failed** | 2.39s | Includes 9 M1a, 6 M1b, and 6 Gate F tests |
| `.venv/bin/pytest packages/events/tests/ -q` | **228 passed, 0 failed** | 0.42s | Includes `PROJECT_CANCELLING` |
| `(cd packages/kernel && ../../.venv/bin/pytest tests/ -q)` | **160 passed, 0 failed** | 0.54s | Zero failures |
| `(cd packages/event_platform && ../../.venv/bin/pytest tests/ -q)` | **56 passed, 0 failed** | 0.12s | Zero failures |
| `.venv/bin/pytest apps/api/tests/test_gate_f_single_orchestrator.py -v` | **6 passed, 0 failed** | 0.23s | Subset of the 84 API tests above |
| **Core M1a/M1b Unique Total (API + Events + Kernel + Event Platform)** | **528 passed, 0 failed** | — | *(Historical note combined 528 + 6 = 534 by counting Gate F twice)* |
| `(cd packages/ai_infrastructure && ../../.venv/bin/pytest tests/ -q)` | **97 passed, 0 failed** | 0.06s | Provider/router/continuity suite |
| `(cd packages/execution && ../../.venv/bin/pytest tests/ -q)` | **254 passed, 18 skipped, 3 failed** | 3.63s | Pre-existing failures in `TestR9OrchestratorScopedException` importing deleted O-1 `autoforge_orchestration.orchestrator` |

---

## 6. Acceptance-Criteria Traceability (`M1a` / `M1b` Scope)

| AC ID | Requirement | Current Live Status | Evidence / Blocker |
|---|---|---|---|
| `AC-21-01` | Single Orchestrator Preservation & Regression Compatibility | **PASS (static + mocked) / FAIL (live async API)** | Gate F 6/6 & API 84/84 pass; live `POST /api/intent/execute` -> Kernel blocked by **Defect 1**. |
| `AC-21-02` | Async Non-Blocking API & 3-Concurrent Isolation | **CONDITIONAL (mocked) / FAIL (live)** | `202` < 200ms & `/status` < 50ms pass with stubbed kernel; live execution blocked by **Defect 1**. |
| `AC-21-03` | Dual-Sequence Ordering, Commit-Before-Delivery, Backpressure & First-Failure | **PASS** | M1a tests (9/9) + real writer death, `QueueFull`, sidecar `OSError`, file+dir `fsync`, subscriber overflow tests pass. |
| `AC-21-04` | Cursor Modes, Retention Boundary, Restart Replay & Snapshot Consistency | **PASS** | M1b tests + live Uvicorn HTTP `W=3` snapshot + `Last-Event-ID: exec:3` replay equivalence pass. |
| `AC-21-05` | Cooperative Cancellation Across Tasks, Threads, HTTP & Subprocesses | **PARTIAL (mocked PASS / live blocked)** | Mocked kernel + PGID subprocess test passes; live `CancellationToken` delivery into Kernel/Execution/MLX blocked by **Defect 1** & **Defect 3**. |
| `AC-21-06` | Zero Synthetic Activity & Simulated Progress | **PASS (Backend)** | `service.py` emits no synthetic activities; only real journaled events exist (`apps/web` is M2–M6 scope). |
| `AC-21-07` | Python Shared Projection Parity Fixtures (M1b portion) | **PASS (Python)** | `test_m1b_shared_projection_fixtures_python` (8/8 scenarios); JS parity belongs to M2. |
| `AC-21-08` | Truthful Power Engine, MLX & Tool Telemetry | **FAIL (Live Canonical Telemetry)** | PowerEngine lifting passes (134 events in `ai_automation`); **live MLX canonical telemetry never fires** because of **Defect 2** (`_adapters` vs `_executors`) and lacks correlation IDs due to **Defect 3**. |
| `AC-21-11` | Frozen MLX Topology Preservation (Live Integration) | **CONDITIONAL** | Attaches cleanly when `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1` is set; default URL in `local_runtime.py:41` is still `:8080/v1`, and `check_health()` returns `False` (**Defect 4**). |
| `AC-21-14` | Persistent Data & Secret Redaction | **PASS** | `AUTOFORGE_DATA_DIR` wiring + key & regex redaction (`Bearer`, `sk-`, PEM) pass. |
| `AC-21-15` | API Security (Host/Origin/CSP/Auth/Size/Traversal) | **PASS (API scope)** | All API security controls verified live (`TestClient`); `WKWebView` navigation lock is M7b scope. |

---

## 7. Verified Defects & Smallest Corrective Changes (Awaiting Owner Authorization)

Per Section 7 modification policy, **no production code was altered** during this verification campaign. The following 4 genuine defects block M1a/M1b acceptance:

### Defect 1 — `CancellationToken` in `Request.configuration` Crashes `RuntimeStateManager` Serialization
- **Files:** `apps/api/src/autoforge_api/service.py:2186`, `packages/kernel/src/autoforge_kernel/kernel.py:508`, `packages/kernel/src/autoforge_kernel/orchestration.py:166`, `packages/power_engines/src/autoforge_power_engines/base.py:209`
- **Root Cause:** `execute_intent_pipeline_async()` inserts the live `CancellationToken` instance (holding `threading.Lock`, `threading.Event`, `asyncio.Event`, and an event loop) into `Request.configuration["cancellation_token"]`. `DefaultProjectInitializer.initialize()` copies `request.configuration` into `project.metadata["configuration"]`, which `RuntimeStateManager` serializes via Pydantic `model_dump(mode="json")`, throwing `Unable to serialize unknown type: <class 'autoforge_api.cancellation.CancellationToken'>` on every unmocked API execution.
- **Architectural Implication:** Breaks `AutoForgeApiService` -> `Kernel` -> `DefaultOrchestrationEngine` completely for real executions while mocked tests pass.
- **Smallest Possible Corrective Change:** Stop placing live `CancellationToken` objects inside durable `Request.configuration` (keep only JSON-serializable `execution_id` in `Request.configuration`), and resolve the active `CancellationToken` via an explicit in-process lookup/context (e.g., `get_active_cancellation_token()` or registry lookup keyed by `execution_id`, plus defensive non-JSON filtering/exclusion for transient runtime handles if any). Ensure `test_m1b_async_202_and_cooperative_cancellation_with_subprocess` (and a new unmocked test) asserts `Request.configuration` is strictly JSON-serializable.

### Defect 2 — `composition_root.py` Queries Non-Existent `_adapters` Attribute on `ExecutorRegistry`
- **Files:** `packages/composition/src/autoforge_composition/composition_root.py:657-659`, `packages/ai_infrastructure/src/autoforge_ai_infrastructure/execution.py:94`
- **Root Cause:** `composition_root.py:657` iterates `getattr(ai_infra.executor_registry, "_adapters", {}).values()`, whereas `ExecutorRegistry` stores bound adapters in `self._executors`. Every bound adapter (`local-m1`, `local-hp`, `openai-compatible`) therefore keeps `_telemetry_sink = None`.
- **Architectural Implication:** Zero `mlx_inference` telemetry events are emitted onto `CanonicalEventBus` or persisted into `ui_events.db` during canonical executions.
- **Smallest Possible Corrective Change:** Replace `getattr(ai_infra.executor_registry, "_adapters", {}).values()` in `composition_root.py:657` with `[ai_infra.executor_registry.get(pid) for pid in ai_infra.executor_registry.bound_providers()]` (or `_executors.values()`), using `ExecutorRegistry`'s public interface.

### Defect 3 — `AIInfrastructureAdapter` Drops Correlation & Cancellation Context on `ExecutionRequest`
- **Files:** `packages/execution/src/autoforge_execution/ai_adapter.py:464-467, 534-537, 627-630, 713-716`, `packages/execution/src/autoforge_execution/context.py`
- **Root Cause:** `AIInfrastructureAdapter` builds `ExecutionRequest(payload=..., parameters=...)` without forwarding `execution_id`, `project_id`, `correlation_id`, or `cancellation_token` from `ExecutionContext`.
- **Architectural Implication:** Even after fixing Defect 2, `mlx_inference` telemetry from `ExecutionEngine` -> `LocalRuntimeProviderAdapter` cannot correlate to `UiEventStore`'s `execution_id`/`project_id`/`correlation_id` (especially `execution_id`, which `ExecutionContext` does not carry unless propagated from `TaskDefinition` / `metadata` / `context`), and in-flight MLX calls cannot check `cancellation_token`.
- **Smallest Possible Corrective Change:** Propagate `execution_id`, `project_id`, `correlation_id` (and active `cancellation_token` reference) from `ExecutionContext` (populated from `loop_context`/`task_def.metadata`) into `ExecutionRequest.parameters` in `AIInfrastructureAdapter._execute_request()`.

### Defect 4 — `OpenAICompatibleProviderAdapter.list_installed_models()` Sends `POST /models` Instead of `GET /models`
- **Files:** `packages/ai_infrastructure/src/autoforge_ai_infrastructure/adapters/openai_compatible.py:111, 123, 177`
- **Root Cause:** `list_installed_models()` calls `self._sync_request("/models", {}, timeout=10.0)`, and `_sync_request()` hardcodes `method="POST"`. Live MLX-LM (`0.31.3`) rejects `POST /v1/models` with `HTTP 404 Not Found`, causing `list_installed_models()` to return `[]` and `check_health()` to return `False`.
- **Architectural Implication:** Any provider readiness or model inventory check via the authorized adapter reports the healthy live MLX server as unhealthy / empty.
- **Smallest Possible Corrective Change:** Add `method: str = "POST"` to `_sync_request()` (sending `data=None` when `method == "GET"`), and call `self._sync_request("/models", None, timeout=10.0, method="GET")` in `list_installed_models()`.

### Operational Configuration Note (Not a Code Bug Unless Frozen Default Is Desired)
- `LocalRuntimeProviderAdapter` defaults to `DEFAULT_LOCAL_RUNTIME_BASE_URL = "http://127.0.0.1:8080/v1"` (`local_runtime.py:41`) unless `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1` is set in the environment. Production deployments / `DesktopSupervisor` must explicitly export `AUTOFORGE_LOCAL_RUNTIME_URL=http://127.0.0.1:19801/v1` (or the default must be verified against Phase 21 policy).

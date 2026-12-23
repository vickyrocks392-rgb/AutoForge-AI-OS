# PHASE 21: INDEPENDENT ARCHITECTURAL DESIGN CHALLENGE & READINESS AUDIT

**Date:** November 28, 2026  
**Role:** Independent Principal Software Architect, Distributed Systems Engineer, Event-Driven Systems Specialist, and macOS Desktop Application Architect  
**Scope:** Adversarial design review of `docs/phase21/` (7 design documents) validated against the actual `AutoForge-AI-OS` repository.  
**Constraint:** Read-only audit. Zero production source files modified.

---

## 1. Executive Verdict

**VERDICT: `NOT READY FOR IMPLEMENTATION`**

Phase 21 cannot safely enter M1 implementation until **seven P0 architectural blockers** and **six P1 design gaps** in the proposal are corrected.

The seven Phase 21 design documents describe a clean, coherent target state—minimalist 3-region UI, monotonic SSE streaming with `Last-Event-ID` replay, FastAPI/Uvicorn transport, and a PyWebView macOS `.app`—but **static inspection of the actual repository proves that several foundational assumptions in the design documents are false**:

1. **SSE + Auth Incompatibility:** Browser `EventSource` cannot send `Authorization: Bearer <token>` headers, yet `ApiAuthenticator` (`apps/api/src/autoforge_api/auth.py`) rejects any request without `Authorization: Bearer ...`.
2. **Non-Durable, Bypassed Event Store:** `EventWriter` (`packages/event_platform/.../event_writer.py`) is 100% in-memory (`dict`), and `CanonicalEventBus.publish()` (`packages/composition/.../composition_root.py`) calls `platform.event_bus.publish()` directly—bypassing `EventHistoryStore`, `EventPersistence`, and `OrderingManager` completely.
3. **Silent Drop of Power Engine Events & Missing Telemetry:** `composition_root.py` (`_publish_engine_event`) silently drops all `PowerEngine` dict events because `isinstance(payload, DomainBaseEvent)` is `False`. Successful MLX inference calls and tool invocations emit **zero** canonical events. Meanwhile, `AutoForgeApiService.execute_intent_pipeline()` fabricates `act_understand` and `act_plan` with hardcoded `model_id="qwen2.5-coder-7b"` before even calling the kernel.
4. **Cross-Loop `asyncio.run` Concurrency Hazard:** `AutoForgeApiService.execute_intent_pipeline()` spawns a `ThreadPoolExecutor` calling `asyncio.run(self.system.kernel.submit_request(...))` when a running event loop is detected—creating a second event loop that will collide with FastAPI/Uvicorn's main event loop and `CanonicalKernelEventBus`'s `asyncio.get_running_loop().create_task()`.
5. **Ephemeral Persistence Root in `AutoForgeApiService`:** `AutoForgeApiService.__init__()` calls `build_autoforge_system()` with `workspace_root=None`, causing `RuntimeStateManager` (`runtime_state.db`) and `PhysicalArtifactStore` to land in a fresh `tempfile.mkdtemp(prefix="autoforge_ws_")` on every server start.
6. **ID Mismatch & Non-Aborting Cancellation:** `service.py` generates `exec-int-...` and `proj-...`, whereas `Kernel.submit_request()` generates its own `uuid.UUID` `project.id`. `Kernel.cancel(project_id, reason)` only transitions `DefaultProjectLifecycleManager.project_statuses` and emits `PROJECT_CANCELLED`; it does **not** cancel an in-flight `asyncio.Task` or `PowerEngine` execution.
7. **Unverified Desktop Dependencies & Wildcard CORS:** Neither `pywebview`, `pyobjc`, nor `pyinstaller` is present in `requirements.lock` or `.venv`. `apps/api/src/autoforge_api/server.py` currently emits `Access-Control-Allow-Origin: *`, exposing local `127.0.0.1` endpoints to any browser tab.

---

## 2. Verified Current-State Architecture

### 2.1 Verification Method & Baseline
- **Static Inspection:** Inspected `apps/api/src/autoforge_api/{server.py,service.py,auth.py,redaction.py,runtime_manager.py}`, `apps/web/public/js/api-client.js`, `packages/kernel/src/autoforge_kernel/{kernel.py,orchestration.py,lifecycle.py}`, `packages/composition/src/autoforge_composition/{composition_root.py,event_bus_adapter.py,capability_router.py,execution_wiring.py}`, `packages/event_platform/src/autoforge_event_platform/{core/event_platform.py,core/event_bus.py,core/event_publisher.py,adapter/canonical_adapter.py,persistence/event_history_store.py,persistence/event_persistence.py,persistence/event_writer.py,routing/ordering_manager.py}`, `packages/events/src/autoforge_events/event_types.py`, `packages/observability/src/autoforge_observability/{engine.py,collector.py}`, `packages/power_engines/src/autoforge_power_engines/base.py`, `packages/execution/src/autoforge_execution/events.py`, `packages/ai_infrastructure/src/autoforge_ai_infrastructure/events.py`, and `requirements.lock`.
- **Executed Tests:** Ran `.venv/bin/pytest apps/api/tests/ -q` → **69 passed, 102 warnings in 8.26s**.
- **Environment Check:** `.venv/bin/python -m pip list` confirmed `fastapi==0.141.1` and `uvicorn==0.53.0` are installed; `pywebview`, `pyobjc`, `pyinstaller`, and `playwright` are **not** installed.

### 2.2 Verified Facts vs. Design Document Assumptions

| Subject | Claim in `docs/phase21/` | Verified Repository Reality |
|---|---|---|
| **Orchestrator** | `DefaultOrchestrationEngine` is the sole canonical orchestrator. | **Verified.** `test_gate_f_single_orchestrator.py` enforces this via AST scan; `autoforge_orchestration` is retired. |
| **HTTP Server** | Synchronous `http.server.HTTPServer` blocks during `execute_intent_pipeline()`. | **Verified.** `server.py` uses `HTTPServer` + `SimpleHTTPRequestHandler`. `create_server()` is directly imported by `test_api_security_auth.py` and `test_api_behavioral_criteria.py` expecting `.serve_forever()`, `.shutdown()`, `.server_close()`, `.server_address`. |
| **FastAPI / Uvicorn** | Already in `requirements.lock`. | **Verified.** `fastapi==0.141.1`, `starlette==1.6.0`, `uvicorn==0.53.0` are in `requirements.lock` and `.venv`. |
| **`EventHistoryStore` Durability** | `UiEventSequencer` ring buffer "backed by `EventHistoryStore`." | **False Assumption.** `EventWriter` (`event_writer.py:33-34`) is purely in-memory (`self._events: dict[uuid.UUID, Event] = {}`). Moreover, `CanonicalEventBus.publish()` calls `platform.event_bus.publish()` directly, bypassing `EventHistoryStore` and `OrderingManager` altogether. |
| **Event Vocabularies** | Single `BaseEvent` / `EventPlatform` schema. | **Partially False.** Two distinct `EventType` enums exist: `autoforge_events.event_types.EventType` (`BaseEvent`) and `autoforge_event_platform.models.event.EventType` (`Event`). `CanonicalEventBus` wraps `BaseEvent` inside `Event.payload["_canonical"]`. |
| **MLX & Tool Telemetry** | `EXECUTION_*` / MLX telemetry events stream live `invocation_id`, tokens, latency, HTTP status. | **False Assumption.** `INFERENCE_STARTED`, `INFERENCE_COMPLETED`, `WORKER_ASSIGNED`, `MODEL_ROUTED` exist only in the retired `packages/orchestration/src/autoforge_orchestration/events.py`. Production `AIInfrastructureEvents` emits only failure/recovery events. No tool-invocation event type exists. |
| **Power Engine Events** | Power Engines emit lifecycle events onto the bus. | **False Assumption.** `PowerEngine._emit_event()` emits plain `dict` payloads; `composition_root.py:546-551` (`_publish_engine_event`) checks `isinstance(payload, DomainBaseEvent)` and silently drops all of them. |
| **Synthetic UI Activities** | "Zero fabricated progress." | **Contradiction in `service.py`.** `execute_intent_pipeline()` (`service.py:2070-2106`) creates synthetic `act_understand` and `act_plan` with `status="completed"` and hardcoded `model_id="qwen2.5-coder-7b"` before calling the kernel. |
| **Kernel `cancel`/`pause`/`resume`** | `POST /api/executions/{id}/cancel` calls `kernel.cancel(...)`. | **Incomplete.** `kernel.cancel(project_id: uuid.UUID, reason: str)` requires a `UUID` `project_id`, whereas `service.py` exposes `exec-int-...`. Furthermore, `DefaultProjectLifecycleManager.cancel_project()` only updates `project_statuses` and emits `PROJECT_CANCELLED`; it does not abort an in-flight `asyncio.Task`. |
| **Persistent Data Root** | State persists in `~/Library/Application Support/AutoForge/`. | **Gap.** `AutoForgeApiService.__init__()` calls `build_autoforge_system()` with no `workspace_root`, defaulting to `tempfile.mkdtemp(prefix="autoforge_ws_")`. |
| **Desktop Shell (`PyWebView`)** | Recommended WKWebView shell. | **Unverified Dependency.** Neither `pywebview` nor `pyinstaller` is in `requirements.lock` or `.venv`. |

---

## 3. Critical Findings

### P0 — Architectural Blockers

#### P0-1: Native `EventSource` Cannot Authenticate Against `ApiAuthenticator`
- **Evidence & Affected Files:** `apps/api/src/autoforge_api/auth.py:99-123`; `docs/phase21/PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md:24,81`; `docs/phase21/PHASE_21_ACCEPTANCE_CONTRACTS.md` (`AC-21-15`).
- **Why It Matters:** Browser `EventSource` does not support custom HTTP headers (`Authorization: Bearer <token>`). `ApiAuthenticator.authenticate()` strictly requires `Authorization: Bearer <token>` unless `AUTOFORGE_API_AUTH_DISABLED=1` (forbidden in desktop builds).
- **Failure Scenario:** Every SSE connection from the UI returns `401 Unauthorized`, entering an infinite reconnect loop. Putting the token in the URL query string (`?token=...`) leaks credentials into server logs, browser history, and proxy/WebKit caches.
- **Required Correction:** Replace `EventSource` in `event-stream-client.js` with a `fetch()`-based SSE stream reader (`ReadableStream` + `TextDecoder`) that sends `Authorization: Bearer <token>` and `Last-Event-ID` headers directly (and supports `AbortController` for clean teardown). Alternatively, issue an `HttpOnly; SameSite=Strict` session cookie for loopback `127.0.0.1` alongside Bearer auth. `fetch()` streaming is simpler, requires zero cookie CSRF surface, and works identically in WKWebView and browsers.
- **Verification Method:** Integration test verifying `GET /api/events/stream` returns `401` without `Authorization`, and `200 text/event-stream` with `Authorization: Bearer <token>` and `Last-Event-ID`.

#### P0-2: `EventHistoryStore` Is In-Memory and Bypassed by `CanonicalEventBus`
- **Evidence & Affected Files:** `packages/event_platform/src/autoforge_event_platform/persistence/event_writer.py:32-34`; `packages/composition/src/autoforge_composition/composition_root.py:276-283`; `packages/event_platform/src/autoforge_event_platform/core/event_bus.py:92,103-154`.
- **Why It Matters:** The design assumes `UiEventSequencer` + `EventHistoryStore` provides durable ordering and replay across server restarts. In reality, `EventWriter` stores events in a Python `dict`, `CanonicalEventBus.publish()` bypasses `EventHistoryStore` and `OrderingManager`, and `EventBus.publish()` never calls `self._ordering_manager`.
- **Failure Scenario:** On API restart or crash, all event history and sequence counters reset to `0`. A reconnecting client sending `Last-Event-ID: 1042` either receives nothing or collides with new `seq: 1..N` events, corrupting the UI timeline.
- **Required Correction:** Add a dedicated, SQLite-backed `UiEventStore` (WAL mode, stored in `<data_root>/ui_events.db` alongside `runtime_state.db`) with an `AUTOINCREMENT` `seq` column (or persisted monotonic counter) and `event_id` `UNIQUE` constraint. Subscribe it to `CanonicalEventBus` (preserving `EventPlatform` as the single bus) so every canonical event receives a durable, crash-safe global `seq`. Retain a small in-memory ring buffer only as a hot read cache over SQLite.
- **Verification Method:** Fault-injection test: emit 50 events, restart the API server process, reconnect with `after_seq=25`, and assert events `26..50` replay in exact order with no `seq` reset.

#### P0-3: Cross-Loop `asyncio.run()` Hazard in `AutoForgeApiService.execute_intent_pipeline()`
- **Evidence & Affected Files:** `apps/api/src/autoforge_api/service.py:2148-2163`; `packages/composition/src/autoforge_composition/event_bus_adapter.py:53-57`.
- **Why It Matters:** When called under FastAPI/Uvicorn (`loop.is_running() == True`), `execute_intent_pipeline()` spawns a `ThreadPoolExecutor` and runs `asyncio.run(self.system.kernel.submit_request(kernel_req))` on a **brand-new event loop** in a worker thread. Meanwhile, `CanonicalKernelEventBus._on_delivery()` calls `asyncio.get_running_loop().create_task(outcome)` and `DefaultOrchestrationEngine` / `Kernel` touch shared `active_projects` and `asyncio` primitives.
- **Failure Scenario:** Concurrent executions or SSE subscribers bound to Uvicorn's main event loop experience `RuntimeError: ... attached to a different loop`, missed `create_task` deliveries, or race conditions on `self.system.kernel.active_projects` and `self._agent_activities`.
- **Required Correction:** Introduce an `async def execute_intent_pipeline_async(...)` method on `AutoForgeApiService` that `await`s `self.system.kernel.submit_request(kernel_req)` directly on Uvicorn's main event loop (launched via `asyncio.create_task()` for `202 Accepted` or `await`ed for `?wait=true`). Keep synchronous `execute_intent_pipeline()` strictly for non-loop sync callers/tests. Move blocking CPU/sync work (e.g., `ModernizationPipeline.run` — already wrapped by `CapabilityRouter` — and `ArtifactPackager`) into `asyncio.to_thread()` if needed.
- **Verification Method:** Concurrency test running 3 simultaneous `POST /api/intent/execute` requests under Uvicorn while streaming `/api/events/stream` and polling `/api/system/status`.

#### P0-4: Silent Drop of Power Engine Events & Missing MLX / Tool Observability
- **Evidence & Affected Files:** `packages/composition/src/autoforge_composition/composition_root.py:546-551`; `packages/power_engines/src/autoforge_power_engines/base.py:117-123`; `packages/ai_infrastructure/src/autoforge_ai_infrastructure/events.py`; `apps/api/src/autoforge_api/service.py:2070-2106`.
- **Why It Matters:** The UI Requirements (`UI-REQ-03`, `UI-REQ-04`) and `AC-21-08` require live visibility of Power Engine stages, workers, tool calls, and real MLX inference (`invocation_id`, tokens, latency, HTTP status). Currently:
  1. `_publish_engine_event` drops all `PowerEngine` events (`dict` != `DomainBaseEvent`).
  2. `AIInfrastructureEvents` emits zero events for successful MLX calls.
  3. No tool-invocation event exists in `autoforge_events`.
  4. `service.py` fabricates `act_understand` and `act_plan` with `qwen2.5-coder-7b`.
- **Failure Scenario:** Either the UI shows nothing during Power Engine / MLX execution (violating `UI-REQ-03`/`04`), or developers are tempted to keep synthetic `service.py` events (violating the Truthfulness Mandate and Architectural Invariant #8).
- **Required Correction:**
  1. Remove synthetic `act_understand` / `act_plan` generation from `service.py` (or emit real `INTENT_ANALYZED` / `PLAN_CREATED` from the actual analyzer).
  2. Update `_publish_engine_event` in `composition_root.py` to lift `PowerEngine` dict events into canonical `BaseEvent` instances (preserving `event_type` / `stage` in `metadata` using existing `EventType` values like `EXECUTION_STARTED`, `REVIEW_*`, `APPROVAL_*`, `LOOP_*`) before calling `canonical_bus.publish()`.
  3. Emit canonical `BaseEvent`s (e.g., `EXECUTION_STARTED` / `EXECUTION_COMPLETED` with `metadata={"telemetry_kind": "mlx_inference", "invocation_id": ..., "model": ..., "prompt_tokens": ..., "completion_tokens": ..., "latency_ms": ..., "http_status": ...}`) at the actual `openai_compatible.py` / `RoutedModelExecutor` call boundary, and similarly for tool invocations in `CustomAIAgentPowerEngine`.
- **Verification Method:** Live run against `127.0.0.1:19801` asserting `UiEventEnvelope` stream contains real `mlx_inference` and `PowerEngine` stage events with non-zero token counts matching the MLX response.

#### P0-5: `execution_id` / `project_id` Correlation Mismatch & Non-Aborting Cancellation
- **Evidence & Affected Files:** `apps/api/src/autoforge_api/service.py:2048-2050,2195`; `packages/kernel/src/autoforge_kernel/kernel.py:329-334,724-735`; `packages/kernel/src/autoforge_kernel/lifecycle.py:298-317`.
- **Why It Matters:** `service.py` creates `exec_id = "exec-int-..."` and `proj_id = "proj-..."`, while `Kernel.submit_request()` creates its own `uuid.UUID` `project.id`. Under `202 Accepted`, the client needs an `execution_id` / `project_id` / `correlation_id` **immediately** to filter SSE events and call `/cancel`, `/pause`, `/resume`. Worse, `kernel.cancel(project_id, reason)` only updates `project_statuses` and emits `PROJECT_CANCELLED`—it does not cancel the running `asyncio.Task` or `PowerEngine` loop.
- **Failure Scenario:** User clicks Cancel; backend emits `PROJECT_CANCELLED`, UI shows `CANCELLED`, while the backend `PowerEngine` / MLX loop continues burning 24 GB unified memory and writing files in the background.
- **Required Correction:**
  1. Pass a pre-generated `UUID` `project_id` and `correlation_id` (or `execution_id`) in `Request.configuration` (or register the mapping before `submit_request` begins) and return `{ execution_id, project_id, correlation_id, initial_seq }` in `202 Accepted`.
  2. Maintain an `ExecutionTaskRegistry` in `AutoForgeApiService` mapping `execution_id` / `project_id` → `(asyncio.Task, asyncio.Event cancel_flag)`. On `POST /api/executions/{id}/cancel`, invoke `await kernel.cancel(project_uuid, reason)`, set `cancel_flag`, and call `task.cancel()` (handling `asyncio.CancelledError` cleanly in `DefaultOrchestrationEngine` / `KernelExecutionEngineAdapter`).
- **Verification Method:** Cancel test: start an execution, wait for `PROJECT_RUNNING`, call `POST /api/executions/{id}/cancel`, verify `PROJECT_CANCELLED` is emitted, `asyncio.Task.done() == True`, and zero further MLX requests occur.

#### P0-6: Ephemeral `workspace_root` in `AutoForgeApiService` Breaks Persistence
- **Evidence & Affected Files:** `apps/api/src/autoforge_api/service.py:89`; `packages/composition/src/autoforge_composition/composition_root.py:286-292`.
- **Why It Matters:** `AutoForgeApiService.__init__()` calls `build_autoforge_system()` without `workspace_root`. `composition_root.py` falls back to `tempfile.mkdtemp(prefix="autoforge_ws_")`, placing `runtime_state.db`, `artifacts/`, and `autoforge_learning_state/` in `/var/folders/...` on every launch.
- **Failure Scenario:** Quitting and relaunching `AutoForge AI OS.app` (or upgrading the `.app` bundle) loses all projects, execution history, checkpoints, and artifacts—directly violating `AC-21-14`.
- **Required Correction:** Accept `data_dir: Path | None = None` (defaulting from `AUTOFORGE_DATA_DIR` env var, set by `DesktopSupervisor` to `~/Library/Application Support/AutoForge`) in `AutoForgeApiService` and pass `workspace_root=str(data_dir)` to `build_autoforge_system()`, `builds_dir`, and `dist_dir`.
- **Verification Method:** Restart test: create a project and run an execution, restart API with the same `AUTOFORGE_DATA_DIR`, and verify `GET /api/projects` and `GET /api/executions/{id}/snapshot` return the persisted state.

#### P0-7: Wildcard CORS (`Access-Control-Allow-Origin: *`) on Local API Server
- **Evidence & Affected Files:** `apps/api/src/autoforge_api/server.py:88,101,273,290`.
- **Why It Matters:** Any website open in the user's browser can issue cross-origin requests to `http://127.0.0.1:8787` and read responses if auth is disabled or probe local endpoints.
- **Failure Scenario:** Malicious webpage probes `127.0.0.1:8787/api/system/status` or attempts CSRF/token brute-force against local API.
- **Required Correction:** Remove `Access-Control-Allow-Origin: *`. Restrict CORS to exact same-origin (`http://127.0.0.1:<port>`) or disallow cross-origin requests altogether (since the UI is served from the same `127.0.0.1:<port>` origin in both browser and WKWebView). Validate `Origin` / `Host` headers on mutating endpoints (`POST`/`DELETE`) to prevent DNS rebinding.
- **Verification Method:** Security test sending `Origin: https://evil.example` to `/api/*` and asserting no `Access-Control-Allow-Origin` header is returned and `POST` with foreign `Origin` is rejected (`403`).

---

### P1 — Must Resolve Before Implementation

#### P1-1: `PyWebView` & Packaging Dependencies Not in `requirements.lock`
- **Evidence:** `requirements.lock` and `.venv/bin/pip list` contain neither `pywebview`, `pyobjc`, nor `pyinstaller`.
- **Why It Matters:** Building an `.app` on macOS arm64 with `PyInstaller` + `pywebview` + `mlx` + `mlx-metal` (native `.metallib` / `.dylib` extensions) frequently fails due to Metal shader / dynamic library bundling issues.
- **Required Correction:** Run a minimal Spike in M7 before committing to `PyInstaller`: test whether a **relocatable `.venv` + lightweight Swift/NSApplication or Python launcher** inside `AutoForge AI OS.app/Contents/MacOS/` is more reliable than `PyInstaller` for `mlx`/`uvicorn` subprocesses, and pin exact `pywebview` / `pyobjc-framework-Cocoa` / `pyobjc-framework-WebKit` versions in `requirements.lock`.
- **Verification Method:** Clean-room `.app` launch test from `/Applications/` with no repo `PYTHONPATH` or `.venv` activation.

#### P1-2: `create_server()` Backward-Compatibility Breakage for Existing Tests
- **Evidence:** `apps/api/tests/test_api_security_auth.py:45` and `apps/api/tests/test_api_behavioral_criteria.py:21,309` call `create_server(host="127.0.0.1", port=0, ...)` and expect `.serve_forever()`, `.shutdown()`, `.server_close()`, and `.server_address`.
- **Why It Matters:** Replacing `HTTPServer` in `server.py` naively will break the existing 69-test API suite.
- **Required Correction:** Provide an ASGI `create_app(...) -> FastAPI` factory for production `uvicorn`, AND keep `create_server(...)` as a thin wrapper around `uvicorn.Server` (binding `socket` first for `port=0` → `.server_address`) exposing `.serve_forever()`, `.shutdown()`, and `.server_close()`—or update the test fixtures explicitly in M1.
- **Verification Method:** `.venv/bin/pytest apps/api/tests/` passes 100% after M1.

#### P1-3: Snapshot-vs-Stream Race Condition (Duplicate or Missed Events)
- **Evidence:** `docs/phase21/PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md:27,54-58`.
- **Why It Matters:** If the UI opens `GET /api/events/stream` and fetches `GET /api/executions/{id}/snapshot` concurrently without a strict sequence watermark, events emitted *during* snapshot serialization can be missed or double-applied.
- **Required Correction:**
  1. Snapshot endpoint reads `last_seq` **and** state atomically (or reads `last_seq = store.max_seq()` *before* reading state, or replays `[snapshot_seq + 1 ..]` from `UiEventStore`).
  2. Client must **first** fetch `snapshot` (`snapshot.last_seq`), **then** open `GET /api/events/stream?execution_id=...&after_seq=<snapshot.last_seq>`.
  3. Reducer must be idempotent: ignore any event with `seq <= lastAppliedSeq` or `event_id in seenEventIds`.
- **Verification Method:** Concurrency test emitting 200 events at 1ms intervals while a client fetches snapshot + opens stream; assert final projected state equals full-stream projection with 0 gaps and 0 duplicates.

#### P1-4: MLX Process Ownership & Detection Ambiguity (`DesktopSupervisor`)
- **Evidence:** `docs/phase21/PHASE_21_MAC_DESKTOP_ARCHITECTURE.md:35-46`.
- **Why It Matters:** Probing `http://127.0.0.1:19801/v1/models` only tells you *something* is listening on `:19801`. If it's a wrong model or hung process, blindly attaching causes cryptic failures; blindly killing it violates the rule against killing unowned MLX processes.
- **Required Correction:**
  - Verify `GET http://127.0.0.1:19801/v1/models` returns HTTP 200 **and** contains `"mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2"`.
  - If `:19801` is healthy with the expected model → **attach** (`owned_mlx = False`; never kill on exit).
  - If `:19801` is occupied by a *different* model or unresponsive process → **fail closed with a clear UI/dialog error** ("Port 19801 is occupied by an incompatible/unresponsive process; stop it manually or free port 19801"). Never `kill` an unowned process.
  - Only if `:19801` is unbound (`ECONNREFUSED`) → spawn managed `mlx_lm.server` (`owned_mlx = True`, tracked in its own process group, terminated on app exit).
- **Verification Method:** Supervisor unit tests covering: (a) unbound port → spawn & terminate; (b) healthy expected MLX → attach & do not terminate; (c) port occupied by wrong model → fail closed without killing.

#### P1-5: Unbounded Memory Growth in `AutoForgeApiService` In-Memory Caches
- **Evidence:** `apps/api/src/autoforge_api/service.py:100-105` (`_agent_activities`, `_executions_drilldown`, `_project_outputs`).
- **Why It Matters:** For a long-running desktop app on a 24 GB Mac mini running a 30B MLX model, unbounded in-memory lists/dicts will leak RAM over multiple runs.
- **Required Correction:** Bound in-memory caches (e.g., LRU / `deque(maxlen=...)`) and serve historical snapshots/threads from `RuntimeStateManager` (`runtime_state.db`) and `UiEventStore` (`ui_events.db`).

#### P1-6: Token Injection & Exposure in WKWebView
- **Evidence:** `docs/phase21/PHASE_21_MAC_DESKTOP_ARCHITECTURE.md:41` ("Inject session token via secure preload/header (never persisted to disk)").
- **Why It Matters:** `WKWebView` does not automatically attach custom headers to subresource/XHR/`fetch` requests unless intercepted or injected into JS memory. Putting the token in `localStorage` or DOM attributes risks persistence/XSS leakage.
- **Required Correction:** Pass the per-launch token to the WKWebView JS context via `window.evaluate_js()` (PyWebView) into a **closure-scoped** JS variable (never `localStorage`, `sessionStorage`, `window.AUTOFORGE_TOKEN`, or DOM), or use a custom `WKURLSchemeHandler` / initial bootstrap `POST` exchange.

---

### P2 — Important Implementation Risks

- **P2-1: Large Event Volumes & UI Rendering JANK:** Rapid token/tool/stage events can freeze WKWebView DOM if every event triggers full re-render. *Correction:* Batch DOM updates via `requestAnimationFrame` and virtualize/window the `Raw Events` inspector list (cap rendered DOM rows to last 500, keep full buffer in store or paginated query).
- **P2-2: Shutdown During Active Executions:** `DesktopSupervisor` shutdown (`Cmd+Q`) must prompt the user if an execution is active ("Cancel active execution and quit?"), rather than silently abandoning or corrupting in-flight work, and must checkpoint/cancel cleanly within a bounded timeout (e.g., 5s) before `SIGTERM` → `SIGKILL`.
- **P2-3: `redact_secrets` Coverage Gaps:** `apps/api/src/autoforge_api/redaction.py` redacts by dict key substring only (`secret`, `password`, `api_key`, etc.). Bearer tokens or keys embedded inside string values (e.g., exception tracebacks, stdout/stderr, curl commands) are **not** redacted. *Correction:* Add regex value-redaction (e.g., `Bearer\s+[A-Za-z0-9._-]+`, `sk-[A-Za-z0-9]{16,}`) in both `redact_secrets()` and desktop log formatters.
- **P2-4: `last_seq` vs. `after_seq` Per-Execution vs. Global Stream:** If `GET /api/events/stream?execution_id=X` filters events by `execution_id`, a global `seq` will have non-contiguous `seq` numbers for execution `X` (e.g., `10, 14, 19`), which would falsely trigger `incoming.seq > lastAppliedSeq + 1` gap detection on the client! *Correction:* Either assign a **per-execution monotonic `exec_seq`** (starting at 1 per `execution_id`) for execution-scoped streams while keeping global `seq` for the global stream, OR include `prev_exec_seq` / stream all events to the client and filter in the store. **Per-execution `exec_seq` + global `seq`** is cleanest and prevents false gap-resync storms during concurrent executions.

### P3 — Improvements

- **P3-1: Schema Versioning on `UiEventEnvelope`:** Add `"schema_version": 1` to `UiEventEnvelope` and `ExecutionSnapshot` so future UI/desktop upgrades can detect incompatible cached/replayed payloads cleanly.
- **P3-2: `--safe-mode` & Crash-Loop Detection:** Implement a crash-counter marker in `~/Library/Application Support/AutoForge/run/` (e.g., 3 unclean exits within 60s automatically triggers `--safe-mode`, skipping auto-resume of failed runs).

---

## 4. Event Architecture Assessment

### 4.1 Authority, Ordering, Sequence Scope, and Durability

| Dimension | Proposed Design | Assessment & Required Correction |
|---|---|---|
| **Event Authority** | `EventPlatform` + `BaseEvent` | **Retain** `CanonicalEventBus` as the sole internal bus. Fix `composition_root.py` so `PowerEngine`, `ai_infrastructure` (MLX telemetry), and `agent` tool calls publish canonical `BaseEvent`s onto `CanonicalEventBus` instead of being dropped or omitted. |
| **Sequencer Placement** | `UiEventSequencer` subscribed to `EventPlatform` | **Correct placement**, provided it subscribes to `CanonicalEventBus` (all categories) and writes synchronously into SQLite (`UiEventStore`) before fanning out to `asyncio.Queue`s for active SSE clients. |
| **Sequence Scope** | Single global `seq` | **Insufficient for filtered streams (P2-4).** Concurrent executions on a filtered stream (`?execution_id=X`) will see gaps in global `seq` (`10, 14, 19`), triggering false gap-detection resyncs. **Fix:** Assign both `seq` (global monotonic) and `exec_seq` (per-`execution_id` monotonic). Gap detection checks `seq` on the global stream and `exec_seq` on execution-filtered streams. |
| **Durability** | In-memory 10k ring buffer + `EventHistoryStore` | **Broken (P0-2).** `EventWriter` is an in-memory `dict`. **Fix:** Persist `UiEventEnvelope` rows in SQLite (`<data_root>/ui_events.db`, WAL mode, `seq INTEGER PRIMARY KEY AUTOINCREMENT`, `event_id TEXT UNIQUE`). Keep an in-memory ring buffer (e.g., 2,000 events) only as a hot cache. |
| **Replay & Window Expiry** | `Last-Event-ID` + `resync_required` | **Good pattern**, but SQLite retention (e.g., last 100,000 events or 7 days) makes out-of-window rare; if `after_seq < min_available_seq` (or `after_seq > max_seq` after DB reset), emit `event: resync_required` with `{ min_seq, max_seq }`. |
| **Snapshot Consistency** | `GET /api/executions/{id}/snapshot` | **Racy if unordered (P1-3).** **Fix:** Under a read transaction / lock, capture `snapshot_seq` and build `ExecutionSnapshot` from `RuntimeStateManager` + `UiEventStore` events up to `snapshot_seq`. Client fetches snapshot *first*, then connects SSE with `after_seq=snapshot.last_seq`. |
| **Duplicate & Gap Handling** | `lastAppliedSeq` + bounded LRU `seenEventIds` | **Sound**, once `exec_seq` is used for per-execution streams and `seq <= lastAppliedSeq` / `event_id in seenEventIds` are dropped idempotently. |
| **Payload Filtering** | `redact_secrets()` | **Extend** `redact_secrets()` with regex value-redaction (`Bearer ...`, `sk-...`, private key blocks) before writing to `UiEventStore` and before SSE serialization. |

### 4.2 Corrected End-to-End Event Flow

```text
User Prompt (POST /api/intent/execute)
  │
  ▼
AutoForgeApiService (async)
  ├─ Generates execution_id, project_id (UUID), correlation_id
  ├─ Registers (execution_id, project_id) in ExecutionTaskRegistry
  ├─ Spawns asyncio.create_task(kernel.submit_request(Request(..., configuration={"project_id": project_id, ...})))
  └─ Returns 202 Accepted { execution_id, project_id, correlation_id, initial_seq }
       │
       ▼
AutoForgeKernel -> DefaultOrchestrationEngine -> KernelExecutionEngineAdapter
  ├─ CommercialCapabilityRouter -> PowerEngine / ModernizationPipeline
  ├─ ExecutionEngine / RoutedModelExecutor -> MLX (127.0.0.1:19801/v1)
  └─ Emits BaseEvent (Kernel, Loop, Task, PowerEngine lifted, MLX inference, Tool, Review, Approval, Artifact, Failure)
       │
       ▼
CanonicalEventBus (sole internal bus)
  ├─► ObservabilityPlatform (metrics, traces, logs)
  └─► UiEventSequencer
        ├─ Redact secrets (keys + regex values)
        ├─ Assign global `seq` + per-execution `exec_seq`
        ├─ Persist atomically to SQLite `ui_events.db` (WAL)
        └─ Fan-out `UiEventEnvelope` to per-subscriber `asyncio.Queue`s
             │
             ▼
GET /api/events/stream (fetch ReadableStream + Authorization: Bearer + Last-Event-ID)
  ├─ Replay missed events from `ui_events.db` where seq > after_seq (or emit `resync_required`)
  └─ Stream live `UiEventEnvelope`s + `: keepalive` every 15s
       │
       ▼
Frontend `ExecutionProjectionStore` (pure deterministic reducer)
  └─ Updates Timeline, Threads Sidebar, and Inspector Drawer
```

### 4.3 Event Authority & Truthful Observability Mapping

| UI Activity | Authoritative Backend Source | Event / State Currently Available | Required Change |
|---|---|---|---|
| **User request & task creation** | `AutoForgeKernel.submit_request` / `RuntimeStateManager` | `PROJECT_CREATED`, `INTENT_ANALYZED`, `PLAN_CREATED` | Remove synthetic `act_understand` / `act_plan` from `service.py`. |
| **Kernel orchestration phases** | `DefaultOrchestrationEngine` / `DefaultProjectLifecycleManager` | `PROJECT_PLANNING`, `PROJECT_RUNNING`, `PROJECT_PAUSED`, `PROJECT_RESUMED`, `PROJECT_COMPLETING`, `PROJECT_FINISHED`, `PROJECT_FAILED`, `PROJECT_CANCELLED` | Ensure `start_project()` / `cancel_project()` transitions are always valid and `ExecutionTaskRegistry` aborts the `asyncio.Task`. |
| **Engineering loop lifecycle** | `DefaultOrchestrationEngine` / `ExecutionEvents` | `LOOP_STARTED`, `LOOP_PLANNING`, `LOOP_EXECUTING`, `LOOP_REMEDIATING`, `LOOP_COMPLETED`, `LOOP_ESCALATED`, `LOOP_FAILED` | Already emitted; ensure `execution_id` / `project_id` is in `metadata` or `correlation_id`. |
| **Power Engine selection & stages** | `CommercialCapabilityRouter` & `PowerEngine` (`base.py`) | `PowerEngine._emit_event` emits plain `dict`s (`POWER_ENGINE_STARTED`, `STAGE_*`), **currently dropped** in `composition_root.py` | Lift `PowerEngine` dict events to `BaseEvent` in `_publish_engine_event` and emit a `capability.routed` metadata event from `CommercialCapabilityRouter`. |
| **Worker activity & task DAG** | `ExecutionEngine` / `DefaultWorkerDispatchCoordinator` | `TASK_CREATED`, `TASK_STARTED`, `TASK_COMPLETED`, `TASK_FAILED`, `EXECUTION_STARTED`, `EXECUTION_COMPLETED` | Include `worker_id` and `worker_type` in event `metadata`; do not invent worker names in `service.py`. |
| **Tool invocations** | `CustomAIAgentPowerEngine` / `AgentRuntime` | **None emitted.** Only counted (`tool_calls_executed`). | Emit `BaseEvent` (e.g., `EXECUTION_STARTED`/`COMPLETED` with `metadata.telemetry_kind="tool_call"`, `tool_name`, `duration_ms`, `status`) at tool dispatch boundary. |
| **Local MLX model inference** | `openai_compatible.py` / `RoutedModelExecutor` | **None emitted on success.** Only `FAILURE_DETECTED` / `RECOVERY_*` on failure. | Emit `BaseEvent` with `metadata.telemetry_kind="mlx_inference"`, `invocation_id`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `http_status` (using `UNAVAILABLE` if omitted by server). |
| **Validation, review & HITL** | `ConcreteReviewEngine` / `SecurityPlatform` | `REVIEW_STARTED`, `REVIEW_COMPLETED`, `REVIEW_APPROVED`, `REVIEW_REJECTED`, `APPROVAL_REQUESTED`, `APPROVAL_DECIDED` | Wire inline HITL cards strictly to `APPROVAL_REQUESTED` / `REVIEW_*` and `POST /api/hitl/decision`. |
| **Errors, retries & recovery** | `AIInfrastructureEvents` / `Kernel` | `FAILURE_DETECTED`, `RECOVERY_STARTED`, `RECOVERY_COMPLETED`, `RECOVERY_FAILED`, `SERVICE_DEGRADED`, `CHECKPOINT_RESTORED` | Surface directly; distinguish `retrying` (`RECOVERY_STARTED`) vs `recovered` (`RECOVERY_COMPLETED`) vs `failed`. |
| **Artifact generation & delivery** | `ArtifactPipeline` / `ArtifactPackager` | `ARTIFACT_CREATED`, `ARTIFACT_UPDATED` | Ensure SHA-256 checksum and `project_id` are included in metadata. |
| **Unknown / unavailable state** | N/A | N/A | Render explicit `"Unknown / Unavailable"` badge; never coerce to `"Completed"` or `"Healthy"`. |

---

## 5. UI Architecture Assessment

The proposed **3-region layout** (Threads Sidebar, Conversation & Live Execution Timeline, Collapsible Inspector Drawer) is **sound and sufficient**, provided it enforces the following boundaries:

1. **Zero Legacy 24-View Bleed:** Retire the 24 `data-view` tabs (`apps/web/public/index.html`) completely. Advanced diagnostics (Workers, MLX Inference, Reviews, Artifacts, Raw Events) live exclusively inside the collapsible Inspector Drawer, while System Health and Settings live in lightweight modal/drawer overlays.
2. **Concurrent Executions & History:** The Threads Sidebar groups runs into `Active` (non-terminal) and `Recent` (terminal, loaded from `GET /api/projects` + `GET /api/executions`). Switching threads fetches `GET /api/executions/{id}/snapshot` and subscribes/filters `ExecutionProjectionStore` without dropping background streams for other active runs.
3. **Component & State Boundaries (`apps/web/public/js/`):**
   - `store/event-stream-client.js`: `fetch()` + `ReadableStream` SSE client with `Authorization: Bearer`, `Last-Event-ID`, exponential backoff (`1s..30s`), and `resync_required` handling.
   - `store/execution-store.js`: Pure reducer (`applySnapshot(snapshot)`, `applyEvent(envelope)`) keyed by `execution_id`, tracking `lastSeq`, `lastExecSeq`, and bounded `seenEventIds` (e.g., 5,000 IDs).
   - `api/api-client.js`: Authenticated `fetch()` wrapper with in-memory closure token.
   - `components/{sidebar,timeline,composer,inspector,health-modal}.js`: Stateless renderers subscribing to `ExecutionProjectionStore` via `requestAnimationFrame`-batched updates.
4. **Accessibility & Responsiveness:** Keyboard navigation (`Cmd+K` / `Esc` to toggle Inspector, `aria-live="polite"` on status badges, minimum 1280×800 support with auto-collapsed Inspector below 1100px).

---

## 6. macOS Desktop Architecture Assessment

1. **Packaging Technology (`PyWebView` + `WKWebView` vs. Alternatives):**
   - **Verdict:** **PyWebView (`WKWebView` backend)** is the right choice for a personal-use macOS app on a 24 GB Mac mini running a 30B MLX model—it avoids Electron's ~200–300 MB Chromium overhead and avoids adding a Rust toolchain (Tauri) to a pure-Python monorepo.
   - **Packaging Caveat (P1-1):** Do **not** blindly use `PyInstaller --onefile` with `mlx`/`mlx-metal`; Metal `.metallib` and native extensions frequently break in single-file bundles. Prefer a **relocatable `.venv` + lightweight launcher** inside `AutoForge AI OS.app/Contents/MacOS/` (or `PyInstaller --onedir` verified against live MLX). Ad-hoc `codesign --force --deep --sign -` is sufficient for personal local use.
2. **Process Ownership (`DesktopSupervisor`):**
   - **MLX (`127.0.0.1:19801`):** Probe `/v1/models`. If healthy and serving `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`, **attach** (`owned_mlx=False`, never kill on exit). If unbound, spawn `mlx_lm.server` (`owned_mlx=True`, own process group). If bound to an incompatible/unresponsive process, **fail closed** with an actionable dialog.
   - **API (`uvicorn` on `127.0.0.1:<ephemeral_port>`):** Always owned (`owned_api=True`). Poll `/api/system/status` (15s timeout). On unexpected exit, auto-restart up to 3 times with backoff; if 3 crashes occur in 60s, show crash dialog + offer `--safe-mode`.
   - **Shutdown Sequence (`Cmd+Q` / `SIGTERM`):** Check active executions → prompt user if active → `ApplicationRuntimeManager.stop_all()` → `kernel.cancel()` / `kernel.shutdown()` → `SIGTERM` API (5s wait → `SIGKILL`) → `SIGTERM` owned MLX (if `owned_mlx=True`).
3. **Persistence & Logging Layout:**
   - Pass `AUTOFORGE_DATA_DIR=~/Library/Application Support/AutoForge` so `runtime_state.db`, `ui_events.db`, `builds/`, `dist/`, `artifacts/`, and `config.json` all live outside `.app`.
   - Logs in `~/Library/Logs/AutoForge/{desktop,api,mlx}.log` (`RotatingFileHandler`, 10 MB × 5, secret-redacted).
4. **Security:** Loopback-only (`127.0.0.1`), per-launch `secrets.token_urlsafe(32)`, no wildcard CORS, WKWebView navigation delegate restricted to `http://127.0.0.1:<port>/*` (external links open via `NSWorkspace`), and `NSOpenPanel` for folder selection.

---

## 7. Acceptance Criteria Audit (`AC-21-01` – `AC-21-16`)

| AC ID | Classification | Gap / Weakness | Measurable Replacement / Addition |
|---|---|---|---|
| `AC-21-01` | **Objectively testable and sufficient** | — | Keep as-is (`test_gate_f_single_orchestrator.py` + AST check). |
| `AC-21-02` | **Testable but incomplete** | Doesn't test concurrent executions or `create_server` compatibility. | Add: 3 concurrent `POST /api/intent/execute` requests return `202` in < 200ms while `GET /api/system/status` (< 50ms) and SSE heartbeats continue uninterrupted. |
| `AC-21-03` | **Testable but incomplete** | Doesn't verify `exec_seq` on filtered streams or `schema_version`. | Require both global `seq` and per-execution `exec_seq` strictly monotonic with `schema_version >= 1`. |
| `AC-21-04` | **Testable but incomplete** | Doesn't test server restart durability or snapshot-stream boundary. | Add fault-injection: restart API mid-run, reconnect with `Last-Event-ID`, assert zero `seq` reset and zero missed/duplicate events across snapshot + stream handoff. |
| `AC-21-05` | **Testable but incomplete** | Doesn't verify actual `asyncio.Task` termination on cancel. | Assert `cancel` aborts the underlying `asyncio.Task` (`task.done() == True`) and stops further MLX calls within 2s, not just emitting `PROJECT_CANCELLED`. |
| `AC-21-06` | **Objectively testable and sufficient** | — | Also assert `service.py` emits zero synthetic `act_understand`/`act_plan` items. |
| `AC-21-07` | **Ambiguous** | "renders cleanly" is subjective. | Assert 3-region DOM structure (`sidebar`, `timeline`, `inspector`), 0 legacy 24-tab selectors, and zero horizontal overflow (`scrollWidth <= clientWidth`) at `1280×800` and `1440×900`. |
| `AC-21-08` | **Testable but incomplete** | Currently impossible for MLX/tools/PowerEngines without P0-4 fix. | Assert live `UiEventEnvelope`s from `PowerEngine`, `tool_call`, and `mlx_inference` (with real `prompt_tokens`/`completion_tokens` or explicit `Unavailable`) appear in Inspector. |
| `AC-21-09` | **Objectively testable and sufficient** | — | Keep as-is; assert UI stays in `PENDING`/`CANCELLING` until backend event confirms terminal state. |
| `AC-21-10` | **Objectively testable and sufficient** | — | Keep as-is; assert `fetch()` stream reconnects with `Last-Event-ID` and `Authorization` header. |
| `AC-21-11` | **Objectively testable and sufficient** | — | Keep as-is; assert `127.0.0.1:19801/v1` + `Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` only. |
| `AC-21-12` | **Testable but incomplete** | Doesn't test incompatible/occupied `:19801` failure mode. | Add: if `:19801` serves wrong model, supervisor fails closed with user dialog and does **not** kill the foreign process. |
| `AC-21-13` | **Testable but incomplete** | Must distinguish owned vs. attached MLX. | Assert 0 orphaned owned PIDs on `Cmd+Q`, and assert **attached** external MLX PID remains alive on quit. |
| `AC-21-14` | **Testable but incomplete** | Doesn't test regex value redaction in logs. | Assert `runtime_state.db`, `ui_events.db`, and `builds/` survive `.app` replacement; assert `Bearer ...` / `sk-...` values are redacted in logs. |
| `AC-21-15` | **Testable but incomplete** | Doesn't test CORS / `Origin` validation. | Assert `Access-Control-Allow-Origin` is never `*`, foreign `Origin` `POST`s return `403`, and unauthenticated `/api/events/stream` returns `401`. |
| `AC-21-16` | **Objectively testable and sufficient** | — | Keep as-is; test `.app` launch from `/Applications/` with repo directory renamed/inaccessible. |

---

## 8. Corrected Implementation Architecture

- **Retain Untouched:**
  - `autoforge_kernel.orchestration.DefaultOrchestrationEngine`, `AutoForgeKernel` core pipeline, `CommercialCapabilityRouter` routing logic, `PowerEngine`s' 11-stage execution logic, `ExecutionEngine`, Context Engineering / Compaction, and the frozen MLX topology (`127.0.0.1:19801/v1`, `Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`).
  - `ApiAuthenticator` (`auth.py`) and `SecurityPlatform`.
- **Modify (Minimal, Targeted):**
  - `apps/api/src/autoforge_api/server.py`: Upgrade to `FastAPI` + `uvicorn` (`create_app()` + backward-compatible `create_server()`), remove `Access-Control-Allow-Origin: *`, add `Origin` validation, add `GET /api/events/stream`, `GET /api/executions/{id}/snapshot`, `POST /api/executions/{id}/{cancel,pause,resume}`.
  - `apps/api/src/autoforge_api/service.py`: Accept `data_dir` → `build_autoforge_system(workspace_root=...)`, remove synthetic `act_understand`/`act_plan`, add `execute_intent_pipeline_async()` + `ExecutionTaskRegistry` for real cancellation, bound in-memory caches.
  - `apps/api/src/autoforge_api/redaction.py`: Add regex value-redaction for bearer tokens and API keys.
  - `packages/composition/src/autoforge_composition/composition_root.py`: Lift `PowerEngine` dict events in `_publish_engine_event` into canonical `BaseEvent`s.
  - `packages/ai_infrastructure` / `packages/power_engines/agent`: Emit canonical `BaseEvent`s for MLX inference and tool calls.
- **Add:**
  - `apps/api/src/autoforge_api/event_stream.py`: `UiEventSequencer` + SQLite `UiEventStore` (`ui_events.db`) + `ExecutionSnapshotBuilder` + `UiEventEnvelope` (`schema_version: 1`).
  - `apps/web/public/`: Minimalist 3-region ES-module UI (`store/event-stream-client.js` using `fetch()` `ReadableStream`, `store/execution-store.js`, `api/api-client.js`, `components/*`).
  - `apps/desktop/`: `supervisor.py`, `mlx_manager.py`, `main.py` (PyWebView `WKWebView`), `logging_setup.py`, and `scripts/build_mac_desktop.py`.

---

## 9. Revised Implementation Roadmap

1. **Gate 0 — Design Corrections (Before M1):** Update `PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md`, `PHASE_21_MAC_DESKTOP_ARCHITECTURE.md`, and `PHASE_21_ACCEPTANCE_CONTRACTS.md` with the P0/P1 fixes above.
2. **M1a — Event Truthfulness & Persistence Wiring:** Fix `_publish_engine_event`, add MLX/tool `BaseEvent` telemetry, remove synthetic `service.py` activities, wire `data_dir` to `build_autoforge_system()`, and build `UiEventSequencer` + SQLite `UiEventStore`. *(Gate: `apps/api/tests/` + event persistence tests pass).*
3. **M1b — Async ASGI Server, SSE & Real Cancellation:** Upgrade `server.py` to `FastAPI`/`uvicorn` (preserving `create_server()`), add `ExecutionTaskRegistry`, `execute_intent_pipeline_async()`, SSE streaming, snapshot endpoint, and CORS/`Origin` hardening. *(Gate: concurrency, `401` auth, `Last-Event-ID` replay, and cancel tests pass).*
4. **M2–M3 — Event-Driven Frontend Core & 3-Region Layout:** Implement `fetch()`-based `event-stream-client.js`, `execution-store.js`, closure-scoped token `api-client.js`, and 3-region UI replacing the 24-tab monolith. *(Gate: reducer unit tests + `1280×800` layout test pass).*
5. **M4–M6 — Live Observability, Inspector, HITL & Recovery:** Wire Timeline, Inspector (Workers, MLX Inference, Reviews, Artifacts, Raw Events), Cancel/Pause/Resume, and `resync_required` UX. *(Gate: Playwright/WebKit E2E tests pass).*
6. **M7a — Packaging Spike:** Validate `PyWebView` + relocatable `.venv` (vs. `PyInstaller`) with `mlx` on macOS arm64 and pin dependencies in `requirements.lock`.
7. **M7b–M8 — Desktop Supervisor & `.app`/`.dmg` Build:** Implement `DesktopSupervisor`, MLX attach/spawn/fail-closed logic, `~/Library/Application Support/AutoForge/` layout, and `scripts/build_mac_desktop.py`. *(Gate: unit + clean-room `.app` launch tests pass).*
8. **M9–M10 — Full-Stack E2E & Clean-Room Certification:** Run full regression + live MLX (`127.0.0.1:19801`) E2E + clean-room `.app` verification outside repo.

---

## 10. Final Readiness Decision

**Phase 21 is `NOT READY FOR IMPLEMENTATION` as currently specified.**

Before starting M1, the following exact design corrections must be incorporated into the Phase 21 specification:
1. Switch SSE client from `EventSource` to `fetch()` `ReadableStream` with `Authorization: Bearer <token>` and `Last-Event-ID` (P0-1).
2. Replace in-memory `EventHistoryStore` dependency with a SQLite-backed `UiEventStore` (`ui_events.db`) assigning both global `seq` and per-execution `exec_seq` (P0-2, P2-4).
3. Eliminate `ThreadPoolExecutor` + `asyncio.run()` in `service.py` in favor of native `async` execution on Uvicorn's main event loop (P0-3).
4. Lift `PowerEngine` dict events in `composition_root.py`, emit real MLX/tool `BaseEvent`s, and remove synthetic `service.py` activities (P0-4).
5. Unify `execution_id`/`project_id` correlation at `202 Accepted` and add `ExecutionTaskRegistry` for real `asyncio.Task` cancellation (P0-5).
6. Wire `AUTOFORGE_DATA_DIR` (`~/Library/Application Support/AutoForge`) into `build_autoforge_system(workspace_root=...)` (P0-6).
7. Remove wildcard CORS (`*`), add `Origin` validation, and define atomic snapshot-to-stream handoff (P0-7, P1-3).

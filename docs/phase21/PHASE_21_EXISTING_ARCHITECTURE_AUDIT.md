# PHASE 21: EXISTING ARCHITECTURE AUDIT
## AutoForge AI OS — UI, Event Streaming, and Desktop Readiness

**Date:** November 28, 2026  
**Scope:** Read-only readiness audit of current frontend (`apps/web`), backend API (`apps/api`), canonical event backbone (`packages/events`, `packages/event_platform`, `packages/observability`), kernel (`packages/kernel`), and macOS desktop packaging capabilities.

---

## 1. Current Frontend Architecture (`apps/web`)

- **Implementation:** Vanilla HTML/CSS/JS monolith with no build system, no component framework, and no state store:
  - `apps/web/public/index.html` (1,073 lines) — 24 separate sidebar `data-view` panels (`entry`, `command-center`, `output`, `capabilities`, `projects`, `planning`, `research`, `design`, `coding`, `workforce`, `models`, `nodes`, `knowledge`, `observability`, `live-activity`, `workflows`, `executions`, `reviews`, `artifacts`, `hitl-center`, `legacy-workspace`, `experience`, `self-improvement`, `settings`).
  - `apps/web/public/js/app.js` (3,242 lines) — imperative DOM manipulation, global mutable arrays (`workersData`, `projectsData`, `modelsData`, `nodesData`), and manual `refreshView(viewId)` switching.
  - `apps/web/public/js/api-client.js` (307 lines) — `AutoForgeApiClient` using `fetch()` only.
- **Real-Time & Event Capabilities:**
  - **Zero** `EventSource` (SSE) or `WebSocket` usage.
  - Only a single `setInterval(() => { if (currentView === "command-center") loadCommandCenter(); }, 10000)` poll in `app.js`.
  - No monotonic sequence cursor, no event replay, no state reconciliation, and no cancellation/reconnection UX.
- **Authentication Gap:** `api-client.js` sends `Content-Type: application/json` without an `Authorization` header, whereas `apps/api/src/autoforge_api/server.py` enforces `ApiAuthenticator` on all `/api/*` paths except `/api/system/status` (unless `AUTOFORGE_API_AUTH_DISABLED=1` is explicitly set).

---

## 2. Existing Backend API & Event-Streaming Capabilities (`apps/api`)

- **HTTP Transport (`apps/api/src/autoforge_api/server.py`, 576 lines):**
  - Uses Python's synchronous, single-threaded `http.server.HTTPServer` and `SimpleHTTPRequestHandler`.
  - **Critical Bottleneck:** `POST /api/intent/execute` blocks the single HTTP server thread until `AutoForgeApiService.execute_intent_pipeline()` finishes end-to-end. Concurrent UI requests (status, activity, approvals, cancellation) cannot be served while an execution is running.
  - **No Streaming Endpoint:** No SSE (`/api/events/stream`) or WebSocket endpoint exists.
  - **Available Installed Stack:** `fastapi==0.141.1`, `starlette==1.6.0`, and `uvicorn==0.53.0` are already present in `requirements.lock`.
- **Application Service (`apps/api/src/autoforge_api/service.py`, 3,163 lines):**
  - `AutoForgeApiService` holds `self.system` (from `build_autoforge_system()`), `self.observability` (`ObservabilityPlatform`), `self.security` (`SecurityPlatform`), `self.runtime_manager` (`ApplicationRuntimeManager`), and in-memory read caches (`_agent_activities`, `_executions_drilldown`, `_pending_approvals`, `_project_outputs`).
  - `execute_intent_pipeline()` constructs synthetic `act_understand` / `act_plan` items in memory and dispatches a canonical `Request` to `self.system.kernel.submit_request(kernel_req)` -> `DefaultOrchestrationEngine`.
  - **Missing Controls:** No `POST /api/executions/{id}/cancel`, `/pause`, or `/resume` HTTP endpoints are exposed in `server.py`, even though `AutoForgeKernel` (`packages/kernel/src/autoforge_kernel/kernel.py`) already implements `pause()`, `resume()`, `cancel()`, `restart()`, `subscribe_to_events()`, and `submit_approval_decision()`.

---

## 3. Canonical Event Model & Event Bus (`packages/events`, `packages/event_platform`, `packages/composition`)

- **Domain Events (`packages/events`):**
  - `BaseEvent` (`base.py`): Frozen Pydantic model with `event_id` (UUID), `event_type` (`EventType` enum), `event_category` (`EventCategory` enum: `PROJECT`, `TASK`, `EXECUTION`, `ARTIFACT`, `MEMORY`, `SYSTEM_EVENT`, `LOOP`, `APPROVAL`, `FAILURE`, `REVIEW`, `SERVICE`, `CHECKPOINT`, `WORKLOAD`), `occurred_at` (UTC), `correlation_id`, `causation_id`, `aggregate_id`, `aggregate_type`, `version`, `metadata`.
- **Event Platform (`packages/event_platform`):**
  - `EventPlatform` (`core/event_platform.py`) provides `EventBus`, `EventPublisher`, `SubscriptionManager`, `EventQueryEngine`, `ReplayEngine`, `DeadLetterQueue`, `SchemaRegistry`, `EventValidator`, `EventPersistence`, `EventHistoryStore`, `OrderingManager`, and `CorrelationEngine`.
  - `CanonicalKernelEventBus` (`packages/composition/src/autoforge_composition/event_bus_adapter.py`) bridges `AutoForgeKernel` onto `CanonicalEventBus`.
- **Kernel Emission (`packages/kernel/src/autoforge_kernel/orchestration.py` & `kernel.py`):**
  - `DefaultOrchestrationEngine` emits `PROJECT_RUNNING`, `LOOP_STARTED`, `LOOP_PLANNING`, `LOOP_EXECUTING`, `LOOP_COMPLETED`, `LOOP_REMEDIATING`, `LOOP_ESCALATED`, `LOOP_FAILED`, `FAILURE_DETECTED`, and `RECOVERY_*`.
- **Observability (`packages/observability`):**
  - `ObservabilityPlatform` attaches to `self.system.event_platform`, collects events via `collector.py`, and provides `logging.py` (with secret redaction), `metrics.py`, `tracing.py`, and `read_models.py`.

---

## 4. Existing Desktop Packaging & Startup/Shutdown Capabilities

- **Desktop Packaging:** **None.** Repository search confirms zero Electron, Tauri, PyWebView, PyInstaller, `.app` bundle, `Info.plist`, or `LaunchAgents` files.
- **Process Supervision (`apps/api/src/autoforge_api/runtime_manager.py`):**
  - `ApplicationRuntimeManager` manages generated child apps (`builds/{project_id}/app.py`) via `subprocess.Popen`, ephemeral port binding, `/api/health` polling, stdout/stderr ring buffers, and `terminate()`/`kill()` shutdown.
  - It does **not** supervise the AutoForge API server itself or the local MLX inference server (`http://127.0.0.1:19801/v1`).
- **Frozen Inference Topology:**
  - Mac mini M6, 24 GB RAM, Metal, MLX / MLX-LM (`mlx==0.32.2`, `mlx-lm==0.31.3`, `mlx-metal==0.32.2`), `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2` at `http://127.0.0.1:19801/v1`. No Ollama, no cloud fallback.

---

## 5. Summary of Architectural Gaps

1. **Synchronous Single-Threaded HTTP Server:** `http.server.HTTPServer` blocks during `execute_intent_pipeline()`, preventing real-time event streaming and concurrent control requests.
2. **No Backend-to-UI Event Stream or Cursor Replay:** `EventPlatform` events are not projected over SSE/WebSocket with monotonic sequence IDs (`seq`) for reconnect/replay.
3. **Missing Execution Control & Snapshot Endpoints:** Kernel `cancel`/`pause`/`resume` and unified execution state snapshots are not exposed via HTTP.
4. **Monolithic 24-View Dashboard vs. Minimalist Workspace:** `apps/web` exposes 24 fragmented admin tabs instead of a focused, ChatGPT-like conversational execution workspace backed by real-time event projections.
5. **No Mac Desktop Shell or Service Supervisor:** No `.app` bundle, native window wrapper, MLX/API health supervisor, log rotation, or clean macOS Application Support data layout exists.

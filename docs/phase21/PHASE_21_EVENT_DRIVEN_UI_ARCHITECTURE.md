# PHASE 21: EVENT-DRIVEN UI ARCHITECTURE
## Canonical Backend Event Projection, Ordering, Replay, and Reconciliation

**Date:** November 28, 2026  
**Freeze Alignment:** Aligned to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (Gate 0.1 — Single Source of Truth)

---

## 1. Architectural Invariants

- **Single Orchestrator:** `autoforge_kernel.orchestration.DefaultOrchestrationEngine` remains the sole canonical orchestration engine.
- **Single Event Authority (Decision A):** `CanonicalEventBus` (`EventPlatform` + `autoforge_events.BaseEvent`) remains the sole internal domain event authority. `UiEventStore` is a durable append-only journal/projection for UI replay only.
- **Single-Boundary Snapshot Consistency (Decision B):** `UiEventStore` (`ui_events.db`) is the **sole authoritative source** for `ExecutionSnapshot` (never mixed with `runtime_state.db`). Live-only runtime info (e.g., child app PID/port) is served separately via `GET /api/projects/{id}/runtime`.
- **Exact Telemetry Semantics (Decision E):** Zero synthetic `act_understand`/`act_plan` activities, zero invented workers, and zero fabricated token counts.

---

## 2. Backend Transport & Async Execution Upgrade (`apps/api`)

1. **Async ASGI Server (`FastAPI` + `uvicorn`):**
   - `create_app() -> FastAPI` for production Uvicorn; `create_server(...)` preserved as a backward-compatible `uvicorn.Server` wrapper.
   - Remove `Access-Control-Allow-Origin: *`; enforce `Host`/`Origin` validation, `ApiAuthenticator`, strict CSP on HTML responses, `Content-Type: application/json`, 10 MB max body, and path traversal confinement.
2. **Native Async Execution & Cooperative Cancellation (`execute_intent_pipeline_async`):**
   - Awaits `Kernel.submit_request()` on Uvicorn's main loop; blocking sync work runs in `asyncio.to_thread()`.
   - Pre-generates unified `execution_id`, UUID `project_id`, UUID `correlation_id` returned in `202 Accepted` (`< 200ms`).
   - `ExecutionTaskRegistry` manages dual-context `CancellationToken` (`threading.Event` + `asyncio.Event`) across async tasks, worker threads, MLX HTTP requests (bounded `connect=5s`, `read=60s`), and owned subprocess process groups (`SIGTERM` -> 3s -> `SIGKILL`). `CANCELLING != CANCELLED`: `PROJECT_CANCELLED` is emitted only after termination and cleanup succeed (`PROJECT_FAILED` if cleanup fails).
3. **Authenticated Event Stream (`GET /api/events/stream`):**
   - Explicit `cursor_mode=global|execution`, optional `execution_id`, `after_cursor`, and `Last-Event-ID` (`global:<n>` or `exec:<n>`; mismatched mode returns `400`). Legacy `after_seq` is strictly `global` mode.
   - Retention boundary: `C < min_ret - 1` or `C > max_ret` emits `event: resync_required`; `C == min_ret - 1` replays starting at `min_ret`.
   - Backpressure lifecycle: `CONNECTED → OVERFLOW_DETECTED → RESYNC_REQUIRED → DISCONNECTED → SNAPSHOT_RESYNC → RECONNECTED` (per-subscriber `asyncio.Queue(maxsize=1000)`).
   - Emits `: keepalive\n\n` every 15 seconds.
4. **Watermarked Snapshot & Control Endpoints:**
   - `GET /api/executions/{execution_id}/snapshot` — opens SQLite WAL `BEGIN DEFERRED` read transaction on `ui_events.db`, captures `snapshot_seq` / `snapshot_exec_seq`, and folds events `<= W` via `ExecutionSnapshotBuilder` (`projection_version: 1`).
   - `POST /api/executions/{execution_id}/{cancel,pause,resume}` — cooperative `CancellationToken` + `Kernel` lifecycle control.

---

## 3. Durable Event Journal (`JournalWriterThread` + `UiEventStore`)

Per `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` Section 5:

- **Non-Blocking Ingestion & Commit-Before-Delivery:** `UiEventSequencer` subscribes to `CanonicalEventBus.subscribe()`, redacts secrets (keys + regex values), and enqueues onto a bounded `queue.Queue(maxsize=4096)`. A dedicated `JournalWriterThread` writes atomically (`BEGIN IMMEDIATE`) to SQLite WAL (`ui_events.db`, `synchronous=NORMAL`, `busy_timeout=5000`, `wal_autocheckpoint=1000`), assigning global `seq` and per-execution `exec_seq`, and **only after `conn.commit()`** fans out `UiEventEnvelope` (`schema_version: 1`) to SSE subscribers.
- **Fail-Closed Observability & First-Failure Contract:** Queue reserves top 10% (`410` slots) for critical events; informational telemetry sheds at `>= 90%`. On the **first** critical persistence failure or `QueueFull`, `UiEventStore` sets `observability_degraded = True`, writes an atomic emergency sidecar (`<data_root>/.autoforge/journal_degraded.json`), broadcasts `event: observability_degraded`, and blocks execution progression at the next safe checkpoint (never claiming terminal completion). Startup reconciliation persists `incomplete_history = True` in `ui_events.db` (`journal_health`) after crashes, SQLite failures, or incomplete `3.0s` shutdown drains.

---

## 4. PowerEngine Typing & Shared Projection Contract

- **`_publish_engine_event` (`composition_root.py`):** Lifts known `PowerEngine` dict events into typed `BaseEvent`s preserving `original_event_type`, `source_subsystem="PowerEngine"`, `stage`, `execution_id`, `project_id`, `correlation_id`, and `outcome`. Unknown/unmapped event types map to `SYSTEM_EVENT` (`telemetry_kind="unmapped_engine_event"`) without fabricating execution semantics.
- **Shared Fixture Verification:** `ExecutionSnapshotBuilder` (Python) and `ExecutionProjectionStore` (JS) implement identical `projection_version: 1` transition rules and are verified against shared `tests/fixtures/phase21_projection_fixtures.json`.

---

## 5. Frontend Component Architecture (`apps/web`)

Modular ES Modules (`type="module"`), hardened with strict CSP (`script-src 'self'`, `frame-src 'self'`, zero `'unsafe-inline'`), zero `innerHTML` for untrusted/generated content, safe Markdown text/AST rendering, and `<iframe sandbox="" srcdoc="...">` (opaque `null` origin, no `allow-scripts`/`allow-same-origin`, no `/api/artifacts/*/preview` endpoint) for generated HTML previews:

- `js/store/event-stream-client.js` — `fetch()` + `ReadableStream` + `TextDecoder` + `AbortController` (`Authorization: Bearer`, `Last-Event-ID`, `1s..30s` backoff, halts on `401`/`403`).
- `js/store/execution-store.js` — Pure deterministic reducer (`projection_version: 1`) with `seenEventIds` LRU (5,000).
- `js/api/api-client.js` — Authenticated `fetch()` REST client with closure-scoped token.
- `js/components/{sidebar,timeline,composer,inspector,health-modal}.js` — 3-region workspace with `requestAnimationFrame` batching and virtualized `Raw Events` (500 DOM rows).

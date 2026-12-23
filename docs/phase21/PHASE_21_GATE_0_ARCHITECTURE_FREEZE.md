# PHASE 21: GATE 0 / 0.1 — ARCHITECTURAL CORRECTION & DESIGN FREEZE

**Date:** November 28, 2026  
**Status:** FROZEN ARCHITECTURE CONTRACT (Gate 0.1 Reconciled — Single Source of Truth)  
**Scope:** Consolidated authoritative design contract for Phase 21 (Event-Driven UI, Async API & Durable Event Journal, and macOS Desktop Application).  
**Supersedes:** Initial Gate 0 draft and all prior draft assumptions. All sibling Phase 21 documents reference and align strictly to this freeze.

> **Evidence & Statement Classification Legend:**
> - **[Verified in existing source]** — Directly observed in repository source files.
> - **[Required implementation change]** — Required modification to existing code for M1–M8.
> - **[Architectural decision]** — Binding Gate 0 / Gate 0.1 design rule.
> - **[Test specification]** — Verification scenario to be implemented and executed in M1–M10.
> - **[Unresolved risk]** — Genuine risk requiring empirical validation.

---

## 1. Non-Negotiable Architectural Invariants

1. **Single Canonical Orchestrator [Verified in existing source / Architectural decision]:** `autoforge_kernel.orchestration.DefaultOrchestrationEngine` remains the sole canonical production orchestrator. Zero competing orchestrators.
2. **Canonical Execution Lifecycle [Verified in existing source / Architectural decision]:** `AutoForgeApiService` -> `AutoForgeKernel.submit_request()` -> `DefaultOrchestrationEngine` -> `KernelExecutionEngineAdapter` -> `CommercialCapabilityRouter` -> the five Commercial `PowerEngine`s (11-stage lifecycle) / `ModernizationPipeline`.
3. **Single Internal Event Authority [Verified in existing source / Architectural decision]:** `EventPlatform` and `CanonicalEventBus` (`packages/event_platform/src/autoforge_event_platform/adapter/canonical_adapter.py`) remain the sole internal domain event authority. `UiEventSequencer` and `UiEventStore` are downstream observability and replay infrastructure only.
4. **Deterministic-First Validation & Context Engineering [Verified in existing source / Architectural decision]:** Existing deterministic-first validation, Context Engineering, and Context Compaction pipelines remain unchanged.
5. **Local-First & Frozen Inference Topology [Verified in existing source / Architectural decision]:**
   - **Host:** Mac mini M6, 24 GB unified memory, Apple Metal.
   - **Runtime:** MLX / MLX-LM (`mlx==0.32.2`, `mlx-lm==0.31.3`, `mlx-metal==0.32.2`).
   - **Model:** `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`.
   - **Endpoint:** `http://127.0.0.1:19801/v1`.
   - **Forbidden:** No Ollama, no cloud fallback, no alternative inference endpoints or model substitutions.

---

## 2. Five Mandatory Architectural Decisions

| Decision | Title | Frozen Rule |
|---|---|---|
| **Decision A** | **One Event Authority** | `CanonicalEventBus` is the sole internal event authority. `UiEventStore` is a durable append-only journal/projection for UI replay only; it never generates execution activity, claims execution outcomes, or replaces `CanonicalEventBus`. |
| **Decision B** | **Single-Source Snapshot Consistency** | `UiEventStore` (`ui_events.db`) is the **sole authoritative source** for reconstructing `ExecutionSnapshot`. `RuntimeStateManager` (`runtime_state.db`) is **never** queried during snapshot construction (eliminating cross-database atomicity claims). Under a SQLite WAL `BEGIN DEFERRED` read transaction, `GET /api/executions/{id}/snapshot` reads watermark `W` and folds only events committed at or before `W`. Client replays SSE strictly after `W`, guaranteeing `Projection(snapshot at W + events after W) == Projection(full ordered event history)`. |
| **Decision C** | **Thread-Safe Cooperative Cancellation** | Cooperative cancellation via a dual-context `CancellationToken` (`threading.Lock` + `threading.Event` + `asyncio.Event`) is the primary mechanism across Uvicorn tasks, worker threads, `PowerEngine` stages, MLX HTTP requests, tool dispatch, and subprocess process groups. `CANCELLING != CANCELLED`: `PROJECT_CANCELLED` is emitted only after actual termination and cleanup complete. `asyncio.Task.cancel()` is strictly a bounded emergency fallback. |
| **Decision D** | **Attach-Only MLX Supervision** | `DesktopSupervisor` operates in **ATTACH-ONLY** mode for `http://127.0.0.1:19801/v1`. If healthy and serving `mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`, attach. If unavailable, report inference unavailable. If serving the wrong model or unresponsive, fail closed with an actionable error. Never kill unowned processes; never silently spawn a replacement MLX server. |
| **Decision E** | **Exact Telemetry Semantics** | Every UI-visible event originates from a real backend operation or explicit state snapshot. Zero synthetic progress (`act_understand`/`act_plan` removed), zero invented workers, zero guessed model names, zero fabricated token counts. Unavailable metrics remain `null` / `"Unavailable"`. |

---

## 3. Canonical Component Boundaries

```text
+-----------------------------------------------------------------------------------+
| macOS Desktop Shell: AutoForge AI OS.app (PyWebView / WKWebView)                  |
|  - DesktopSupervisor (ATTACH-ONLY MLX :19801, owns Uvicorn API :ephemeral)        |
|  - Strict CSP + WKNavigationDelegate Lock (127.0.0.1:<port>/* only)               |
|  - Token Injection: closure-scoped JS memory via evaluate_js (no localStorage)    |
+-----------------------------------------+-----------------------------------------+
                                          | Loopback HTTP + fetch() SSE
                                          | Authorization: Bearer <token>
                                          v
+-----------------------------------------------------------------------------------+
| API Transport Layer: apps/api/src/autoforge_api/server.py (FastAPI + Uvicorn)     |
|  - Host & Origin validation (no wildcard CORS *), ApiAuthenticator (SHC-02)       |
|  - create_app() (ASGI) + create_server() (backward-compatible test wrapper)       |
|  - REST Control & Snapshot + GET /api/events/stream (explicit cursor_mode)        |
+-----------------------------------------+-----------------------------------------+
                                          | Native async on Uvicorn event loop
                                          v
+-----------------------------------------------------------------------------------+
| Application Service: apps/api/src/autoforge_api/service.py (AutoForgeApiService)  |
|  - execute_intent_pipeline_async() + ExecutionTaskRegistry (CancellationToken)    |
|  - Bounded LRU caches; persistent data root (AUTOFORGE_DATA_DIR)                  |
|  - Zero synthetic activities                                                      |
+-----------------------------------------+-----------------------------------------+
                                          | Canonical Request + Correlation + Token
                                          v
+-----------------------------------------------------------------------------------+
| Canonical Kernel & Orchestration (Unchanged Core)                                 |
|  - AutoForgeKernel -> DefaultOrchestrationEngine -> KernelExecutionEngineAdapter  |
|  - CommercialCapabilityRouter -> PowerEngine (11-stage) / ModernizationPipeline   |
|  - OpenAICompatibleProviderAdapter -> MLX (127.0.0.1:19801/v1)                    |
+-----------------------------------------+-----------------------------------------+
                                          | BaseEvent (domain, PowerEngine, MLX, tool)
                                          v
+-----------------------------------------------------------------------------------+
| Sole Event Authority: CanonicalEventBus (EventPlatform)                           |
|  ├─► ObservabilityPlatform (metrics, traces, redacted logs)                       |
|  └─► UiEventSequencer (bounded queue maxsize=4096)                                |
|        └─► Dedicated JournalWriterThread -> SQLite WAL (ui_events.db)             |
|              ├─ Redacts secrets (keys + regex values)                             |
|              ├─ Assigns global `seq` + per-execution `exec_seq` atomically        |
|              └─ Post-commit fan-out to SSE subscriber queues (maxsize=1000)       |
+-----------------------------------------------------------------------------------+
```

---

## 4. Identity & Correlation Contract (With Source-Evidence Classification)

### 4.1 Target Correlation Contract [Required implementation change]

1. **Ingress Generation (`POST /api/intent/execute`):**
   - `execution_id`: `exec-<uuid4_hex[:12]>`
   - `project_id`: `uuid.UUID` (pre-generated **once** and passed via `Request.configuration["project_id"]`)
   - `correlation_id`: `uuid.UUID` (pre-generated **once** and passed via `Request.configuration["correlation_id"]`)
   - `initial_seq`: `int` (current `UiEventStore.max_seq()` at acceptance time)
2. **`202 Accepted` Response:**
   ```json
   {
     "execution_id": "exec-a1b2c3d4e5f6",
     "project_id": "550e8400-e29b-41d4-a716-446655440000",
     "correlation_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
     "initial_seq": 1041,
     "status": "ACCEPTED"
   }
   ```

### 4.2 Source-Evidence vs. Implementation-Requirement Matrix

| Subsystem / Boundary | Current Source Reality | Classification | Required M1a/M1b Change |
|---|---|---|---|
| `AutoForgeApiService.execute_intent_pipeline` (`service.py:2048-2050`) | Generates `exec-int-...`, `proj-...`, `trace-...` locally. | **[Verified in existing source]** | Pre-generate canonical `execution_id`, UUID `project_id`, UUID `correlation_id` and pass in `Request.configuration`. |
| `DefaultProjectInitializer.initialize` (`request_intake.py:145`) | Constructs `Project(...)` which mints a new `uuid4()` `project.id`, ignoring `request.configuration["project_id"]`. | **[Verified in existing source]** | **[Required implementation change]**: Honor `request.configuration.get("project_id")` when provided. |
| `AutoForgeKernel.submit_request` (`kernel.py:340`) | Calls `self.identifier_generator.generate_correlation_id()` unconditionally. | **[Verified in existing source]** | **[Required implementation change]**: Honor `request.configuration.get("correlation_id")` when provided. |
| `CommercialCapabilityRouter.invoke` (`capability_router.py:312, 172`) | Accepts `project_id` and injects `custom_parameters["project_id"]`. | **[Verified in existing source]** | **[Required implementation change]**: Also propagate `execution_id` and `correlation_id` in `custom_parameters`. |
| `PowerEngineContext` (`power_engines/base.py:76, 128, 177`) | Mints independent `pe-exec-...` `execution_id`; `_emit_event` omits `correlation_id` and API `execution_id`. | **[Verified in existing source]** | **[Required implementation change]**: Propagate API `execution_id`, `project_id`, and `correlation_id` from `custom_parameters` into `PowerEngineContext` and `_emit_event`. |
| `OpenAICompatibleProviderAdapter.execute` (`openai_compatible.py`) | Does not emit canonical `BaseEvent`s or receive `execution_id`/`correlation_id` telemetry context. | **[Verified in existing source]** | **[Required implementation change]**: Pass correlation context and emit `mlx_inference` `BaseEvent`s. |
| Tool dispatch (`CustomAIAgentPowerEngine`), `ArtifactPackager`, `UiEventStore`, `ExecutionProjectionStore` | Tool events not emitted; `UiEventStore` & `ExecutionProjectionStore` do not exist yet. | **[Unverified / Not yet implemented]** | **[Required implementation change]**: Propagate `{execution_id, project_id, correlation_id}` through all M1a/M1b/M2 components. |

---

## 5. Dedicated `JournalWriterThread`, Bounded Queue & SQLite Persistence (Correction 3)

### 5.1 Strategy Evaluation & Selection [Architectural decision]

| Dimension | Option A: Sync Write in Subscriber Callback | Option B: Dedicated `JournalWriterThread` + Bounded Queue **(Selected)** | Option C: Async Writer on Event Loop |
|---|---|---|---|
| **Event Ordering** | Strict under `RLock` | **Strict** (single writer thread drains FIFO queue) | Fails when publishers run in `to_thread()` |
| **Durability** | Commit-before-delivery | **Commit-before-delivery** (SSE fan-out occurs *only* after `conn.commit()`) | Requires cross-loop bridging |
| **Publisher Blocking** | Blocks publisher during SQLite/checkpoint I/O | **Non-blocking** (`queue.put_nowait`, `maxsize=4096`) | N/A for sync threads |
| **Uvicorn Loop Impact** | Can stall `/api/system/status` & SSE heartbeats | **Zero** Uvicorn loop SQLite I/O | Shares loop with HTTP |
| **Backpressure** | None (unbounded stall) | **Explicit** (high-water shedding + `QueueFull` fail-closed `observability_degraded`) | Explicit |

### 5.2 Six Event Publication Lifecycle States [Required implementation change]

1. **Observed:** `CanonicalEventBus.publish(event)` invokes `UiEventSequencer._on_event(event)` [Verified in existing source: `EventBus.publish()` dispatches synchronously].
2. **Accepted for Journaling:** Secret-redacted `BaseEvent` is enqueued via `queue.put_nowait()` into `JournalWriterThread`'s bounded queue (`maxsize=4096`).
3. **Persisted:** `JournalWriterThread` executes `INSERT INTO ui_events ...` inside `BEGIN IMMEDIATE`.
4. **Committed:** `conn.commit()` returns successfully. **No event is ever claimed durable before this step.**
5. **Available for Replay:** Immediately visible to `UiEventStore` WAL `BEGIN DEFERRED` readers.
6. **Available to SSE Subscribers:** Post-commit, `JournalWriterThread` schedules SSE fan-out (`loop.call_soon_threadsafe(...)`).

### 5.3 Journal Queue Overflow, First-Failure Contract & Recovery Semantics [Architectural decision]

- **Critical vs. Informational Event Classification & Reserved Capacity:**
  - *Critical Events:* `PROJECT_*` (including `PROJECT_CANCELLING`, `PROJECT_CANCELLED`, `PROJECT_FINISHED`, `PROJECT_FAILED`), `EXECUTION_*`, `APPROVAL_*`, `FAILURE_DETECTED`, `RECOVERY_*`, `ARTIFACT_CREATED`.
  - *Informational Telemetry:* `mlx_inference`, `tool_call`, `STAGE_*` progress.
  - **Reserved Critical Capacity:** `JournalWriterThread`'s bounded queue (`maxsize=4096`) reserves the top 10% (`410` slots; threshold `3686`) exclusively for Critical Events. Informational telemetry is shed *only* when queue depth `>= 3686`, immediately setting `observability_degraded = True` and incrementing `shed_event_count`. Critical events are **never** silently shed.
- **First-Failure & Emergency Sidecar Contract (When SQLite Is Unavailable):**
  - On the **very first** critical persistence failure (either `QueueFull` at `4096` or SQLite commit/I/O error in `JournalWriterThread`):
    1. Immediately set `observability_degraded = True` in memory and record `{execution_id, event_id, event_type, event_category, last_confirmed_seq, last_confirmed_exec_seq, failure_reason, occurred_at}` in `failed_persistence_alerts` (`maxlen=200`).
    2. Write an atomic **emergency recovery sidecar** (`<data_root>/.autoforge/journal_degraded.json` via temp-file + `fsync` + `os.replace`, `< 1 KB`) recording the affected `execution_id`, `first_failed_event_id`, `event_category`, and `last_confirmed_seq`. *(This sidecar is emergency recovery metadata only—never a second event bus or domain-event authority. If the entire filesystem is `ENOSPC`/read-only, the in-memory flag + SSE broadcast + immediate safe-checkpoint halt still fire.)*
    3. Immediately broadcast `event: observability_degraded` to SSE subscribers and expose `observability_degraded: true` + `incomplete_history: true` on `/api/system/status` and `/api/executions/{id}/snapshot`.
    4. **Block Execution Progression at Next Safe Checkpoint:** Signal `JournalHealthGate` / `CancellationToken` to pause/halt execution progression at the next safe checkpoint. Terminal success (`PROJECT_FINISHED`) or normal completion **must never** be claimed when any required critical event for that execution was not durably committed.
- **Startup Reconciliation & Crash / Incomplete-Drain Recovery:**
  - On startup, `UiEventStore` checks: (a) presence of `journal_degraded.json`, (b) leftover `active_journal_session` lock/marker from an unclean crash (`SIGKILL`) or incomplete `3.0s` `drain_and_close()` shutdown, and (c) SQLite WAL recovery status.
  - If any indicator is present, `UiEventStore` persists an `incomplete_history = True` record for affected executions in `ui_events.db`'s `journal_health` table once SQLite is writable, ensuring restarts visibly mark incomplete timelines in the UI (`OBSERVABILITY DEGRADED — INCOMPLETE HISTORY`).
  - **Safe Resumption Conditions:** New executions may proceed only after `JournalWriterThread` passes a SQLite write/commit health check and `journal_degraded.json` is archived/cleared; historical affected executions retain `incomplete_history = True` permanently.
- **Shutdown With Pending Events:** `JournalWriterThread.drain_and_close(timeout=3.0)` stops accepting new events, flushes queued items into SQLite `BEGIN IMMEDIATE` commit, and removes `active_journal_session`. If `3.0s` expires with undrained events, `journal_degraded.json` is retained and remaining events are logged as unpersisted (never claimed durable).

### 5.4 SQLite Durability Settings [Architectural decision]

| Setting | Value | Justification |
|---|---|---|
| `PRAGMA journal_mode` | `WAL` | Allows concurrent `BEGIN DEFERRED` snapshot/replay readers without blocking `JournalWriterThread` writes. |
| `PRAGMA synchronous` | `NORMAL` | In WAL mode, `NORMAL` guarantees durability across application crashes without per-event `fsync` overhead (~10x faster than `FULL`); only OS power-loss of uncheckpointed WAL frames is traded. |
| `PRAGMA busy_timeout` | `5000` (5s) | Prevents transient `SQLITE_BUSY` during concurrent reads or WAL checkpoints. |
| `PRAGMA wal_autocheckpoint` | `1000` | Bounds WAL file growth automatically. |
| **Schema & Uniqueness** | `seq INTEGER PRIMARY KEY AUTOINCREMENT`, `event_id TEXT UNIQUE` | Atomic global `seq`; `INSERT ... ON CONFLICT(event_id) DO NOTHING` suppresses duplicates idempotently; `exec_seq` computed as `COALESCE(MAX(exec_seq), 0) + 1 WHERE execution_id = ?` inside the same `BEGIN IMMEDIATE` transaction. |
| **Retention** | 100,000 events or 7 days | Background batched `DELETE` (`1000` rows) outside bursts; pre-migration backups in `backups/`. |

### 5.5 SSE Replay Cursors & Retention Boundaries (Correction 4) [Architectural decision]

Two explicit, non-interchangeable cursor modes are enforced on `GET /api/events/stream`:

| Mode | `cursor_mode` | `execution_id` | Cursor Field | SSE `id:` Format | Replay Query |
|---|---|---|---|---|---|
| **GLOBAL** | `"global"` | Omitted | Global `seq` | `global:<seq>` | `WHERE seq > :after_cursor ORDER BY seq ASC` |
| **EXECUTION** | `"execution"` | Required | Per-execution `exec_seq` | `exec:<exec_seq>` | `WHERE execution_id = :id AND exec_seq > :after_cursor ORDER BY exec_seq ASC` |

- **`Last-Event-ID` & `after_seq`:** `Last-Event-ID` must carry `global:<n>` or `exec:<n>` matching `cursor_mode` (mismatch returns `400 Bad Request`). Legacy `after_seq` is strictly an alias for `cursor_mode=global` and returns `400` if paired with `cursor_mode=execution`.
- **Exact Retention Boundary Math:** Let `min_ret = MIN(cursor)` and `max_ret = MAX(cursor)`, and `C = after_cursor`:
  - Empty store (`max_ret == 0`): `C == 0` tails live; `C > 0` emits `event: resync_required` (`reason: "cursor_ahead_of_store"`).
  - Non-empty store (`min_ret >= 1`):
    - `C < min_ret - 1`: **Window expired** -> emit `event: resync_required` (`{ min_seq: min_ret, max_seq: max_ret, reason: "window_expired" }`).
    - `C == min_ret - 1` (e.g., `min_ret = 100`, `C = 99`): **Valid** -> replays starting at `min_ret` (`100`).
    - `min_ret <= C <= max_ret`: **Valid** -> replays `> C`, then tails live.
    - `C > max_ret`: **DB reset/mismatch** -> emit `event: resync_required` (`reason: "cursor_ahead_of_store"`).

### 5.6 Performance Targets & Apple Silicon Benchmark Plan [Test specification]

> **Targets only (unmeasured in Gate 0.1):** Persistence `< 2ms` p99; Event-to-SSE `< 15ms` p99; `GET /api/system/status` `< 50ms` p99; throughput `>= 500 events/sec`; max pending queue `4096`. **Benchmark Plan (M1a/M9):** Run 3-concurrent-execution burst (1,000 events/sec for 10s) on Mac mini M6 while polling `/api/system/status` and streaming 3 SSE clients.

---

## 6. Authenticated SSE Transport & Subscriber Backpressure (Correction 6)

- **`fetch()` SSE Client (`event-stream-client.js`) [Required implementation change]:** Uses `fetch()` + `ReadableStream` + `TextDecoder` + `AbortController` (`Authorization: Bearer <token>`, `Last-Event-ID`, zero query-string tokens). Handles `: keepalive\n\n` (15s), partial chunks, malformed JSON frames, bounded exponential backoff (`1s..30s`), and halts on `401`/`403` (`AUTH_REQUIRED`).
- **Subscriber Backpressure Lifecycle [Architectural decision]:** `CONNECTED → OVERFLOW_DETECTED → RESYNC_REQUIRED → DISCONNECTED → SNAPSHOT_RESYNC → RECONNECTED`. Each subscriber has `asyncio.Queue(maxsize=1000)`, `overflow_flag: bool`, and `resync_event: asyncio.Event`. On `asyncio.QueueFull`, `_enqueue_for_subscriber` sets `overflow_flag = True`, drains `queue`, and sets `resync_event.set()`. The SSE generator emits `event: resync_required\ndata: {"reason": "slow_consumer", "snapshot_required": true}\n\n` and closes deterministically (`DISCONNECTED`). Client fetches `GET /api/executions/{id}/snapshot` (`SNAPSHOT_RESYNC`) and reconnects (`RECONNECTED`). Slow subscribers never block `JournalWriterThread` or other clients.

---

## 7. Single-Source Snapshot Consistency Contract (Correction 1, Decision B)

1. **Single Consistency Boundary [Architectural decision]:** `UiEventStore` (`ui_events.db`) is the **sole authoritative source** for `ExecutionSnapshot`. `RuntimeStateManager` (`runtime_state.db`) is **never** read inside `GET /api/executions/{execution_id}/snapshot`.
2. **Non-Event-Derived Metadata [Architectural decision]:**
   - Static/lifecycle metadata (`project_name`, `workspace_mode`, `request_summary`, `stages` plan, `artifact` metadata/checksums) is committed as durable events (`PROJECT_CREATED`, `PLAN_CREATED`, `ARTIFACT_CREATED`) to `ui_events.db`.
   - Live-only ephemeral runtime info (child app PID/port from `ApplicationRuntimeManager`) is **excluded** from `ExecutionSnapshot` and served separately via `GET /api/projects/{id}/runtime`.
3. **Protocol & Isolation [Required implementation change]:**
   - `GET /api/executions/{execution_id}/snapshot` opens a `BEGIN DEFERRED` read-only SQLite WAL transaction on `ui_events.db`, reads `snapshot_seq = COALESCE(MAX(seq), 0)` and `snapshot_exec_seq = COALESCE(MAX(exec_seq), 0) WHERE execution_id = ?`, queries `exec_seq <= snapshot_exec_seq`, and folds via `ExecutionSnapshotBuilder` (`projection_version: 1`).
   - Client fetches snapshot **first**, then opens `GET /api/events/stream?execution_id={id}&cursor_mode=execution&after_cursor={snapshot_exec_seq}` and deduplicates via `exec_seq <= lastExecSeq` and `seenEventIds` LRU (5,000).
   - **Invariant:** `Projection(snapshot at W + events after W) == Projection(full ordered event history)`.
4. **8 Required Verification Scenarios [Test specification]:** (1) Pre-snapshot commit, (2) During-snapshot commit, (3) Post-snapshot commit, (4) 2 interleaved concurrent executions, (5) API restart between snapshot and SSE, (6) Duplicate event delivery, (7) Missing/expired replay history (`resync_required`), (8) Snapshot reconstruction after WAL crash recovery.

---

## 8. Async Execution Model [Required implementation change]

- `AutoForgeApiService.execute_intent_pipeline_async()` awaits `Kernel.submit_request()` on Uvicorn's main loop (zero `asyncio.run()` on Uvicorn-owned work); blocking sync work runs in `asyncio.to_thread()`.
- `create_app() -> FastAPI` for production Uvicorn; `create_server(...)` preserved as a thin `uvicorn.Server` wrapper (socket-bound for `port=0` -> `.server_address`) for existing API tests.
- Bounded in-memory caches (`_agent_activities` `deque(maxlen=2000)`, `_executions_drilldown` LRU 200, `_project_outputs` LRU 200).

---

## 9. Thread-Safe Cooperative Cancellation Contract (Correction 2, Decision C)

### 9.1 Synchronization Contract Between `threading` and `asyncio` [Architectural decision]

`CancellationToken` maintains one authoritative state protected by `self._lock = threading.Lock()`:
- `state: Literal["ACTIVE", "CANCELLING", "CANCELLED", "FAILED"]`
- `reason: str | None`, `requested_at: datetime | None`, `cleanup_error: str | None`
- `_thread_flag = threading.Event()` (thread-safe observation in worker threads)
- `_async_flag = asyncio.Event()` + `_loop: asyncio.AbstractEventLoop` (event-loop observation)
- `ack_event = threading.Event()` (set when execution stops scheduling new work)
- `cleanup_complete = threading.Event()` (set when subprocess/staging cleanup finishes)

**State Transition:** `cancel(reason)` acquires `_lock`; if `state == "ACTIVE"`, transitions to `"CANCELLING"`, records `reason`/`requested_at`, sets `_thread_flag.set()`, and schedules `_loop.call_soon_threadsafe(_async_flag.set)` if `_loop` is running.

### 9.2 Context-Specific Deadlines, Limitations & Terminal State [Architectural decision]

1. **Worker Threads (`PowerEngine`, `ModernizationPipeline`, `ArtifactPackager`):** Check `token.is_cancelled()` at every stage/iteration/file boundary. Total cooperative grace deadline: **`10.0s`** after cancel request. Cancelling an `asyncio.Task` does **not** forcibly kill an OS thread blocked in a C/sync call; after `10.0s`, the runner stops awaiting and marks cancellation incomplete/failed if cleanup could not complete.
2. **MLX HTTP Requests (`OpenAICompatibleProviderAdapter`):** [Verified in existing source] `_sync_request()` uses `urllib.request.urlopen(req, timeout=timeout)` (`timeout=60.0s`). Enforces `connect_timeout=5.0s`, `read_timeout=60.0s`, checks `token.is_cancelled()` before each request and between retries (aborting retries immediately). **Honest Limitation:** Cancelling a Python coroutine does **not** abort inference already executing inside the external MLX server (`127.0.0.1:19801`); upon return or `read_timeout`, the adapter discards the response and exits without emitting completion.
3. **Subprocess Termination:** Owned subprocesses (verification commands, `ApplicationRuntimeManager` child apps) run in their own process group (`start_new_session=True` / `os.setsid`). Cancellation sends `os.killpg(pgid, signal.SIGTERM)`, waits **`3.0s`**, then sends `os.killpg(pgid, signal.SIGKILL)`. **Never** signals the external MLX server.
4. **Terminal State & `PROJECT_CANCELLING` Event Contract (`CANCELLING != CANCELLED`) [Required implementation change]:**
   - **Option A Selected:** Define `PROJECT_CANCELLING = "project.cancelling"` consistently in both `autoforge_events.event_types.EventType` (`packages/events/src/autoforge_events/event_types.py`) and `autoforge_event_platform.models.event.EventType` (`packages/event_platform/src/autoforge_event_platform/models/event.py`), matching the 1:1 dotted-value resolution in `resolve_transport_event_type()` (`canonical_adapter.py:137-140`) and existing transitional verbs (`project.planning`, `project.running`, `project.completing`).
   - `POST /api/executions/{id}/cancel` emits `PROJECT_CANCELLING` (`202 Accepted`), **never** `PROJECT_CANCELLED` prematurely. `PROJECT_CANCELLED` is emitted **only after** `ack_event` + subprocess reaping + `.staging/` cleanup succeed. If cleanup fails, transition to `PROJECT_FAILED` (`cancellation_cleanup_failed=true`). `asyncio.Task.cancel()` is used **only** as a bounded emergency fallback after the `10.0s` cooperative grace window.
5. **12 Required Verification Scenarios [Test specification]:** Before execution; during async stage; during worker-thread operation; during MLX HTTP request; during tool execution; during subprocess execution; during artifact packaging; repeated cancel requests; during recovery; app shutdown during cancellation; worker ignoring cancellation; cleanup failure -> `PROJECT_FAILED`.

---

## 10. Typed PowerEngine Events, Truthful Telemetry & Shared Projection (Correction 7, Decision E)

### 10.1 PowerEngine Event Lifting (`_publish_engine_event` in `composition_root.py`) [Required implementation change]

[Verified in existing source] `PowerEngine._emit_event()` emits 10 dict event types. `_publish_engine_event` lifts them into `BaseEvent` preserving `original_event_type`, `source_subsystem="PowerEngine"`, `stage`, `execution_id`, `project_id`, `correlation_id`, `outcome`, `timestamp`, and redacted `metadata`:

| Source `PowerEngine` Event | Canonical `EventType` | `EventCategory` | Preserved Metadata |
|---|---|---|---|
| `POWER_ENGINE_STARTED` | `EXECUTION_STARTED` | `EXECUTION` | `original_event_type`, `source_subsystem="PowerEngine"`, `project`, `delivery_dir` |
| `STAGE_<X>_STARTED` | `TASK_STARTED` | `TASK` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage=<X>`, `execution_id` |
| `STAGE_<X>_COMPLETED` | `TASK_COMPLETED` | `TASK` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage=<X>`, `outcome` |
| `STAGE_<X>_FAILED` | `TASK_FAILED` | `TASK` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage=<X>`, `error` |
| `RISK_DETECTED` | `FAILURE_DETECTED` | `FAILURE` | `original_event_type`, `source_subsystem="PowerEngine"`, `risk` |
| `APPROVAL_REQUIRED` | `APPROVAL_REQUIRED` | `APPROVAL` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage` |
| `APPROVAL_GRANTED` | `APPROVAL_DECIDED` | `APPROVAL` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage`, `decision="granted"` |
| `EXECUTION_RESUMED` | `EXECUTION_RESUMED` | `EXECUTION` | `original_event_type`, `source_subsystem="PowerEngine"`, `stage` |
| `KNOWLEDGE_INGESTION_COMPLETED` | `MEMORY_STORED` | `MEMORY` | `original_event_type`, `source_subsystem="PowerEngine"` |
| `POWER_ENGINE_COMPLETED` | `EXECUTION_COMPLETED` | `EXECUTION` | `original_event_type`, `source_subsystem="PowerEngine"` |
| **Unknown / Unmapped Type** | `SYSTEM_EVENT` | `SYSTEM_EVENT` | `telemetry_kind="unmapped_engine_event"`, `original_event_type`, `source_subsystem="PowerEngine"`, `raw_payload` — **never** coerced to `EXECUTION_STARTED` or `EXECUTION_COMPLETED` |

### 10.2 MLX & Tool Telemetry [Required implementation change]

- Remove synthetic `act_understand` and `act_plan` (and hardcoded `qwen2.5-coder-7b`) from `service.py`.
- Emit `BaseEvent` (`telemetry_kind="mlx_inference"`) at `OpenAICompatibleProviderAdapter.execute()` with `invocation_id`, `model`, `endpoint`, `prompt_tokens` (`int | None`), `completion_tokens` (`int | None`), `latency_ms` (`float | None`), `http_status` (`int | None`). Unavailable values remain `null` (`"Unavailable"` in UI).
- Emit `BaseEvent` (`telemetry_kind="tool_call"`) at tool dispatch boundary with `tool_name`, `duration_ms`, `status`, `worker_id`.

### 10.3 Versioned Shared Projection Contract & Required Fixture Gate [Architectural decision / Test specification]

- **Versions:** `event_schema_version = 1`, `projection_version = 1`, `fixture_schema_version = 1`.
- **Mandatory Implementation Gate (`tests/fixtures/phase21_projection_fixtures.json`):** Created in **M1b** (verified by `pytest` against Python `ExecutionSnapshotBuilder`) and verified for 100% parity in **M2** (by JS unit tests against `ExecutionProjectionStore`). M3 cannot begin until both Python and JS pass all shared fixtures.
- **Required Fixture Cases:** (1) Full happy-path lifecycle, (2) Duplicate `event_id` & `exec_seq <= lastExecSeq` suppression, (3) Out-of-order `exec_seq` gap triggering `resync_required`, (4) Cooperative cancellation (`PROJECT_CANCELLING` -> `CANCELLING` -> `PROJECT_CANCELLED`, plus cleanup failure -> `PROJECT_FAILED`), (5) Retry/recovery (`FAILURE_DETECTED` -> `RECOVERY_STARTED` -> `RECOVERY_COMPLETED`), (6) Unknown PowerEngine event (`SYSTEM_EVENT` `unmapped_engine_event` in `raw_events` without mutating `status`), (7) Secret redaction (`[REDACTED]` preservation), (8) Watermark `W` snapshot + post-`W` replay equivalence.

---

## 11. Complete WKWebView & Local API Security Policy (Correction 5)

### 11.1 Exact Content Security Policy (CSP) Directives [Required implementation change]

Served as an HTTP response header on `GET /` and all HTML responses:

| Directive | Exact Value | Purpose |
|---|---|---|
| `default-src` | `'self'` | Deny all unlisted resource types by default. |
| `script-src` | `'self'` | Allow local ES modules only; zero `'unsafe-inline'`, zero `'unsafe-eval'`, zero remote CDNs. |
| `style-src` | `'self'` | Allow local stylesheets only; zero inline `<style>` execution. |
| `img-src` | `'self' data:` | Allow local assets and inline data-URI icons; block remote tracking pixels. |
| `font-src` | `'self'` | Allow local bundled fonts only. |
| `connect-src` | `'self' http://127.0.0.1:<port>` | Restrict `fetch()` and SSE connections strictly to the local API origin. |
| `frame-src` | `'self'` | Allow sandboxed `<iframe sandbox="">` for generated HTML previews; block external frames. |
| `frame-ancestors` | `'none'` | Prevent clickjacking / embedding. |
| `form-action` | `'self'` | Prevent form submission to external hosts. |
| `base-uri` | `'self'` | Prevent `<base>` tag hijacking. |
| `object-src` | `'none'` | Block plugins/Flash/PDF objects. |

### 11.2 WebView Trust Boundary, Token Lifecycle & Generated Content Safety [Architectural decision]

- **External Navigation & Redirects:** `WKNavigationDelegate` restricts top-level navigation and HTTP redirects strictly to `http://127.0.0.1:<port>/*`. `file://`, `javascript:`, `data:` top-level navigations are blocked; external `http(s)://` links are cancelled in WebView and opened in the user's default browser via `NSWorkspace`. Popups (`createWebViewWithConfiguration`) are denied; downloads are restricted to explicit `/api/artifacts/*/download` user actions.
- **Token Exposure & Trust Boundary:** `secrets.token_urlsafe(32)` generated per launch, invalidated on shutdown, injected once via `window.evaluate_js()` (PyWebView native bridge, not inline `<script>`) into closure-scoped JS memory (never `localStorage`, `sessionStorage`, `window.*`, DOM, or URLs). Same-origin JS trust boundary is mitigated via strict CSP (`script-src 'self'`) and zero `innerHTML` XSS.
- **API Guards:** Loopback `127.0.0.1` only; zero `Access-Control-Allow-Origin: *`; `Host` in `{"127.0.0.1:<port>", "localhost:<port>"}` (`403`); foreign `Origin` rejected (`403`); `ApiAuthenticator` required on `/api/*` (except non-sensitive `GET /api/system/status`); `Content-Type: application/json` + 10 MB max body on mutations; `os.path.realpath` prefix confinement on artifacts/projects; key+regex `redact_secrets()` on all errors/events/logs.
- **Generated Content Safety & Sandboxed `srcdoc` HTML Preview (Option A Selected):**
  - Zero `innerHTML` for untrusted/generated code, Markdown, or HTML; Markdown rendered via safe text-node/AST renderer (allowlisting `http:`/`https:`/`mailto:` links only).
  - **HTML Preview Transport:** Option A (**Sandboxed `srcdoc` Preview**) is selected. The UI fetches HTML artifact text via the authenticated `fetch()` API client (`GET /api/artifacts/{id}/content` returning `text/plain; charset=utf-8` / JSON) and renders it inside `<iframe sandbox="" srcdoc="...">` (empty `sandbox` attribute: no `allow-scripts`, no `allow-same-origin`, no `allow-forms`, no `allow-popups`). No dedicated `/api/artifacts/{id}/preview` HTTP endpoint is exposed.
  - **Isolation Guarantees:** `sandbox=""` places the frame in an opaque `null` origin with zero access to `window.parent`, `localStorage`, cookies, local `/api/*` endpoints, or the closure-scoped Bearer token; scripts, forms, and external resource loads are blocked by both `sandbox=""` and parent CSP (`frame-src 'self'`, `script-src 'self'`). Zero automatic execution of generated artifacts (user must explicitly click `Run`).

---

## 12. Persistent Data Layout, Desktop Lifecycle & Implementation Gates

- **Persistent Root (`AUTOFORGE_DATA_DIR`):** `~/Library/Application Support/AutoForge/` (`runtime_state.db`, `ui_events.db`, `checkpoints/`, `artifacts/`, `builds/`, `dist/`, `autoforge_learning_state/`, `config.json`, `run/desktop.lock`, `backups/`) + `~/Library/Logs/AutoForge/{desktop,api}.log` (10 MB × 5, redacted).
- **Desktop Lifecycle:** PyWebView `WKWebView` (Gate M7a spike for relocatable `.venv` vs `PyInstaller --onedir`), single-instance lock, crash-loop `--safe-mode`, **ATTACH-ONLY** MLX on `127.0.0.1:19801/v1`, active-execution `Cmd+Q` prompt + cooperative cancel, ad-hoc `codesign`, clean-room launch outside repo.
- **Gates:** Gate 0.1 -> M1a -> M1b -> M2 -> M3 -> M4–M6 -> M7a -> M7b–M8 -> M9–M10.
- **Out-of-Scope:** Managed MLX spawning, Electron/Tauri, Ollama, cloud fallback, non-loopback binding, App Store notarization.

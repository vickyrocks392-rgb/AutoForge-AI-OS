# PHASE 21: ACCEPTANCE CONTRACTS
## Measurable Acceptance Criteria (`AC-21-01` through `AC-21-16`)

**Date:** November 28, 2026  
**Freeze Alignment:** Aligned to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (Gate 0.1 — Single Source of Truth)

---

## 1. Canonical Architecture, Async API & Durable Event Journal (`AC-21-01` – `AC-21-05`)

| AC ID | Requirement | Verification Method | Objective Pass Criteria |
|---|---|---|---|
| `AC-21-01` | **Single Orchestrator Preservation & Regression Compatibility** | AST scan + `test_gate_f_single_orchestrator.py` + `pytest apps/api/tests/` | All UI-initiated executions route through `AutoForgeApiService` -> `AutoForgeKernel.submit_request` -> `DefaultOrchestrationEngine`. `create_server()` backward compatibility preserves 100% pass rate on existing regression suite. |
| `AC-21-02` | **Async Non-Blocking API & 3-Concurrent Execution Isolation** | Integration concurrency test (`test_api_concurrency.py`) | Submitting **3 concurrent** `POST /api/intent/execute` requests under Uvicorn returns `202 Accepted` with unified `{ execution_id, project_id, correlation_id, initial_seq }` in `< 200ms` each; `GET /api/system/status` responds in `< 50ms` and SSE heartbeats continue uninterrupted; zero `asyncio.run()` cross-loop errors; `JournalWriterThread` never blocks Uvicorn's loop. |
| `AC-21-03` | **Dual-Sequence Ordering, Commit-Before-Delivery, Backpressure & First-Failure** | Journal & stream contract test (`test_ui_event_store.py`) | `UiEventEnvelope` includes `schema_version=1`, strictly monotonic global `seq`, and per-execution `exec_seq`. `JournalWriterThread` commits to SQLite WAL (`ui_events.db`) **before** SSE fan-out. Duplicate `event_id` is suppressed idempotently. Queue reserves 10% for critical events; **first** critical persistence failure or `QueueFull` writes `journal_degraded.json`, sets `observability_degraded=True`, emits `observability_degraded`, blocks execution at next safe checkpoint, and survives restart via `journal_health`. Subscriber queue overflow (`maxsize=1000`) executes `OVERFLOW_DETECTED -> RESYNC_REQUIRED -> DISCONNECTED -> SNAPSHOT_RESYNC -> RECONNECTED`. |
| `AC-21-04` | **Cursor Modes, Retention Boundary, Restart Replay & Snapshot Consistency** | Fault-injection & concurrency test (`test_snapshot_replay_consistency.py`) | (a) `cursor_mode=global|execution` and `Last-Event-ID` (`global:<n>`/`exec:<n>`) reject mismatched modes (`400`). (b) `C == min_ret - 1` replays `min_ret`; `C < min_ret - 1` or `C > max_ret` emits `resync_required`. (c) API restart mid-run replays missed events with 0 `seq` reset. (d) All 8 snapshot scenarios pass (`Projection(snapshot at W + events after W) == Projection(full ordered event history)` using `ui_events.db` `BEGIN DEFERRED` WAL isolation). |
| `AC-21-05` | **Cooperative Cancellation Across Tasks, Threads, HTTP & Subprocesses** | Cancellation matrix test (`test_cooperative_cancellation.py`) | All 12 cancellation scenarios pass: `CANCELLING != CANCELLED`; `CancellationToken` stops new stages/threads/MLX retries/tool calls; owned subprocess process groups terminate (`SIGTERM` -> 3s -> `SIGKILL`); cleanup failure transitions to `PROJECT_FAILED` (`cancellation_cleanup_failed=true`); `asyncio.Task.cancel()` used only as bounded emergency fallback. |

---

## 2. Event-Driven Minimalist UI, Shared Projection & Truthful Telemetry (`AC-21-06` – `AC-21-10`)

| AC ID | Requirement | Verification Method | Objective Pass Criteria |
|---|---|---|---|
| `AC-21-06` | **Zero Synthetic Activity & Simulated Progress** | Static audit + service/UI E2E test | Zero `act_understand`/`act_plan` synthetic items or hardcoded `qwen2.5-coder-7b` in `service.py`; zero `setInterval`/`setTimeout` progress simulators in `apps/web`; every timeline node maps 1:1 to a real `UiEventEnvelope` or `ExecutionSnapshot`. |
| `AC-21-07` | **Minimalist 3-Region Layout & Shared Projection Equivalence** | Playwright/WebKit DOM E2E + shared fixture test | 3-region DOM (`sidebar`, `timeline`, `inspector`), 0 legacy 24-tab selectors, `scrollWidth <= clientWidth` at `1280×800` & `1440×900`, virtualized `Raw Events` (500 DOM rows). Both Python `ExecutionSnapshotBuilder` and JS `ExecutionProjectionStore` produce identical outputs on `tests/fixtures/phase21_projection_fixtures.json`. |
| `AC-21-08` | **Truthful Power Engine, MLX & Tool Telemetry** | Live run E2E test against `127.0.0.1:19801` | Lifted `PowerEngine` events preserve `original_event_type`/`stage`/`source_subsystem`; unknown `PowerEngine` events map to `SYSTEM_EVENT` (`unmapped_engine_event`) without fabricating semantics. Real `tool_call` and `mlx_inference` events (`invocation_id`, `model`, tokens or `"Unavailable"`, `latency_ms`, `http_status`) render accurately. |
| `AC-21-09` | **Interactive HITL Approval & Cancellation UX** | E2E interactive test | Clicking Approve/Reject or Cancel transitions UI to `PENDING`/`CANCELLING` and only renders terminal state (`CANCELLED`/`FAILED`/etc.) upon receiving the authoritative backend `UiEventEnvelope`. |
| `AC-21-10` | **Authenticated `fetch()` SSE & Reconnect UX** | Network drop + auth expiry E2E test | `event-stream-client.js` uses `fetch()` `ReadableStream` with `Authorization: Bearer` and `Last-Event-ID` (zero query-string tokens); drop transitions pill to `RECONNECTING` and replays to `LIVE`; `401` halts retries (`AUTH_REQUIRED`). |

---

## 3. Native Mac Desktop, Persistence & Security (`AC-21-11` – `AC-21-16`)

| AC ID | Requirement | Verification Method | Objective Pass Criteria |
|---|---|---|---|
| `AC-21-11` | **Frozen MLX Topology Preservation** | Config + network/endpoint audit test | App connects exclusively to `http://127.0.0.1:19801/v1` (`mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`); zero Ollama or cloud fallback calls. |
| `AC-21-12` | **Attach-Only MLX Supervision & Startup Readiness** | Supervisor unit + integration test (`test_desktop_supervisor.py`) | Healthy expected MLX -> attaches (`owned_mlx=False`); unreachable `:19801` -> reports unavailable without spawning; wrong model/unresponsive `:19801` -> fails closed without killing foreign PID; spawns `uvicorn` and opens `WKWebView` after `/api/system/status` 200. |
| `AC-21-13` | **Graceful Shutdown with Active Executions** | Process-tree & active-run shutdown test | `Cmd+Q` / `SIGTERM` during active execution prompts confirmation, runs cooperative cancellation + child app cleanup + `JournalWriterThread.drain_and_close()`, terminates `uvicorn` with 0 orphan owned PIDs, and preserves attached external MLX PID. |
| `AC-21-14` | **Persistent Application Data & Secret Redaction** | Upgrade simulation + redaction test | Data persists in `~/Library/Application Support/AutoForge/` across `.app` replacement. `redact_secrets()` masks sensitive keys and regex values (`Bearer ...`, `sk-...`, private keys) in `ui_events.db` and `~/Library/Logs/AutoForge/`. |
| `AC-21-15` | **WKWebView CSP, Navigation Lock, Origin/Host & Content Safety** | Security audit test (`test_api_security_origin.py` + WebKit security test) | All 14 security criteria pass: loopback-only `127.0.0.1`, no `*` CORS, foreign `Origin`/invalid `Host`/DNS rebinding -> `403`, missing/expired token -> `401`, strict 11-directive CSP (`script-src 'self'`, `frame-src 'self'`), `WKNavigationDelegate` blocks external/redirect/`file://` navigation, zero `innerHTML` XSS on malicious Markdown/HTML (`<iframe sandbox="" srcdoc="...">` blocks scripts/API/parent access), path traversal blocked. |
| `AC-21-16` | **Clean-Room Mac Packaging & Launch** | Clean-room `.app` launch test | `scripts/build_mac_desktop.py` produces ad-hoc signed `AutoForge AI OS.app` and `.dmg`; launching from `/Applications/` (or Finder) with repo directory inaccessible succeeds cleanly. |

# PHASE 21: RISK AND VALIDATION PLAN

**Date:** November 28, 2026  
**Freeze Alignment:** Aligned to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (Gate 0.1 — Single Source of Truth)

---

## 1. Technical & Operational Risks

| Risk ID | Risk Description | Severity | Mitigation Strategy |
|---|---|---|---|
| `R-21-01` | **24 GB Unified Memory Pressure (MLX 30B + Desktop Shell)** | High | Native Cocoa `WKWebView` (`PyWebView`) instead of Electron (~150–300 MB saved); **attach-only** MLX supervision on `:19801` so no duplicate model instance is ever spawned. |
| `R-21-02` | **Async Migration Breaks Sync Kernel/API Tests** | High | `execute_intent_pipeline_async()` for Uvicorn while preserving `create_server()` wrapper (`uvicorn.Server` + socket binding for `port=0`) and `?wait=true`. |
| `R-21-03` | **Event-Loop Blocking, Journal Failure, or Snapshot-Stream Race** | High | Dedicated `JournalWriterThread` + bounded queue (`4096`, 10% reserved critical capacity) writes SQLite WAL (`ui_events.db`) **before** SSE fan-out; single-DB WAL `BEGIN DEFERRED` snapshot at watermark `W`; **first** critical persistence failure writes `journal_degraded.json` sidecar, sets `observability_degraded`, and halts execution at next safe checkpoint; explicit `cursor_mode=global|execution`. |
| `R-21-04` | **Uninterruptible Blocking Worker Threads / In-Flight MLX Requests** | Medium | Dual-context `CancellationToken` (`threading.Event` + `asyncio.Event`); bounded HTTP timeouts (`connect=5s`, `read=60s`); process-group `SIGTERM` -> 3s -> `SIGKILL` for owned subprocesses; `CANCELLING != CANCELLED` until termination & cleanup complete. |
| `R-21-05` | **PyWebView / Metal `.app` Packaging & Gatekeeper Issues** | Medium | Mandatory Gate M7a packaging spike (relocatable `.venv` vs `PyInstaller --onedir`) before M7b/M8; ad-hoc `codesign --force --deep --sign -` for personal local execution. |
| `R-21-06` | **WKWebView / Generated Content XSS, CORS, or Token Leakage** | High | Strict 11-directive CSP (`script-src 'self'`, `frame-src 'self'`, zero `'unsafe-inline'`), `WKNavigationDelegate` URL lock, zero `innerHTML` for untrusted content, `<iframe sandbox="" srcdoc="...">` for HTML preview, `Host`/`Origin` validation, `fetch()` SSE with `Authorization: Bearer`, closure-scoped JS token, key+regex `redact_secrets()`. |
| `R-21-07` | **Slow SSE Subscriber Backpressure & UI Jank** | Medium | Per-subscriber `asyncio.Queue(maxsize=1000)` deterministic lifecycle (`OVERFLOW_DETECTED -> RESYNC_REQUIRED -> DISCONNECTED -> SNAPSHOT_RESYNC -> RECONNECTED`); `requestAnimationFrame` DOM batching; virtualized `Raw Events` (500 DOM rows); bounded backend caches. |
| `R-21-08` | **Shutdown During Active Executions or Foreign `:19801` Conflict** | Medium | Prompt user on `Cmd+Q` if active; cooperative cancel + `ApplicationRuntimeManager.stop_all()` + `JournalWriterThread.drain_and_close()`; attach-only MLX fails closed on wrong model without killing unowned PIDs. |

---

## 2. Validation & Certification Strategy

1. **Unit & Contract Layer:**
   - Backend: `pytest` for `JournalWriterThread` + `UiEventStore` (WAL, `synchronous=NORMAL`, dual `seq`/`exec_seq`, duplicate suppression, `QueueFull`/SQLite failure -> `observability_degraded`), `cursor_mode=global|execution` & `C < min_ret - 1` retention math, subscriber backpressure lifecycle, all 12 cooperative cancellation scenarios, `Host`/`Origin`/CSP/size-limit security, and key+regex `redact_secrets()`.
   - Shared Projection Parity: `ExecutionSnapshotBuilder` (Python) and `ExecutionProjectionStore` (JS) both execute `tests/fixtures/phase21_projection_fixtures.json` and assert identical outputs.
   - Frontend: `fetch()` SSE parser/backoff/`401` halt tests and XSS sanitization tests.
   - Desktop: `DesktopSupervisor` tests covering attach-only MLX, active-execution shutdown prompt, `--safe-mode`, and `~/Library/Application Support/AutoForge/` persistence.
2. **Integration, Benchmark & E2E Layer:**
   - Run 3 concurrent executions under Uvicorn + live MLX (`127.0.0.1:19801`), verify all 8 snapshot consistency scenarios, lifted `PowerEngine` + `mlx_inference` + `tool_call` telemetry, mid-run SSE drop + API restart replay, and Apple Silicon journal throughput benchmark (`>= 500 events/sec`, `< 2ms` p99 persistence target).
3. **Regression & Clean-Room Gate (M9–M10):**
   - Full existing platform suite remains 100% green; `AutoForge AI OS.app` launches cleanly from `/Applications/` outside the repo.

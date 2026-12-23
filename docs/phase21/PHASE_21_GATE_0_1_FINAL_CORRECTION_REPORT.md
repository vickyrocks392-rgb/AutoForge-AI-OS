# PHASE 21: GATE 0.1 — FINAL ARCHITECTURAL CORRECTION & RECONCILIATION REPORT

**Date:** November 28, 2026  
**Gate:** 0.1 — Final Reconciliation, Consistency Verification & Design Freeze  
**Authoritative Freeze:** `docs/phase21/PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`  
**Verdict:** `READY FOR INDEPENDENT ACCEPTANCE` (Documentation-only Gate 0.1; M1a/M1b not started)

---

## 1. Seven-Correction Reconciliation Summary

| Correction | Freeze Section | Reconciled Contract in `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` |
|---|---|---|
| **1. Single-Source Snapshot Consistency** | §2 (Decision B), §7 | `UiEventStore` (`ui_events.db`) is the **sole** authoritative source for `ExecutionSnapshot` under SQLite WAL `BEGIN DEFERRED`; `RuntimeStateManager` (`runtime_state.db`) is never queried in `/snapshot`. Non-event metadata is committed as durable events; live child-app runtime info is served separately via `/api/projects/{id}/runtime`. |
| **2. Thread-Safe Cooperative Cancellation** | §2 (Decision C), §9 | Dual-context `CancellationToken` (`threading.Lock` + `threading.Event` + `asyncio.Event`, `ack_event`, `cleanup_complete`). Explicit deadlines (`connect=5s`, `read=60s` HTTP; `10.0s` worker grace; `3.0s` `SIGTERM` -> `SIGKILL` process groups). `CANCELLING != CANCELLED`. Honest limitation: cannot abort in-flight `urlopen()` / external MLX generation mid-request. |
| **3. `JournalWriterThread`, Bounded Queue & Overflow** | §5.1–5.4 | Dedicated `JournalWriterThread` + bounded queue (`maxsize=4096`). Commit-before-delivery (`conn.commit()` before SSE fan-out). High-water (`>= 90%`) non-critical shedding, `QueueFull` fail-closed `observability_degraded=True`, missing event tracking, safe-checkpoint pause on repeated critical failure, `3.0s` shutdown drain, and justified WAL / `synchronous=NORMAL` / `busy_timeout=5000`. |
| **4. Explicit SSE Cursors & Retention Math** | §5.5 | Non-interchangeable `cursor_mode=global` (`global:<seq>`) and `cursor_mode=execution` (`exec:<exec_seq>`); mismatched `Last-Event-ID` returns `400`. Exact retention boundary: `C < min_ret - 1` or `C > max_ret` -> `resync_required`; `C == min_ret - 1` -> valid replay starting at `min_ret`. |
| **5. Complete WKWebView Security Policy** | §11 | Full 11-directive CSP (`default-src 'self'`, `script-src 'self'`, `style-src 'self'`, `img-src 'self' data:`, `font-src 'self'`, `connect-src 'self' http://127.0.0.1:<port>`, `frame-src 'self'`, `frame-ancestors 'none'`, `form-action 'self'`, `base-uri 'self'`, `object-src 'none'`), `WKNavigationDelegate` lock, closure token + acknowledged trust boundary, zero `innerHTML`, safe Markdown, `<iframe sandbox="">` HTML previews, user-initiated execution only. |
| **6. Event Subscriber Backpressure** | §6 | Per-subscriber `asyncio.Queue(maxsize=1000)` + `overflow_flag` + `resync_event`. Deterministic lifecycle: `CONNECTED → OVERFLOW_DETECTED → RESYNC_REQUIRED → DISCONNECTED → SNAPSHOT_RESYNC → RECONNECTED`. |
| **7. PowerEngine Event Typing & Shared Projection** | §10 | Explicit mapping for all 10 observed `PowerEngine` event types; unknown types map to `SYSTEM_EVENT` (`unmapped_engine_event`) without fabricating semantics. Shared `tests/fixtures/phase21_projection_fixtures.json` verifies identical `ExecutionSnapshotBuilder` (Python) and `ExecutionProjectionStore` (JS) outputs. |

---

## 2. Source-Evidence vs. Implementation-Requirement Matrix

| Claim / Subsystem | Classification | Verified Source Evidence / Required Change |
|---|---|---|
| `DefaultOrchestrationEngine` is sole orchestrator | **Verified in existing source** | `packages/kernel/src/autoforge_kernel/orchestration.py:37`; `test_gate_f_single_orchestrator.py`. |
| `EventBus.publish()` dispatches synchronously | **Verified in existing source** | `packages/event_platform/src/autoforge_event_platform/core/event_bus.py:144-146`. |
| `PowerEngine._emit_event` emits 10 dict event types; `_publish_engine_event` drops dicts | **Verified in existing source** | `packages/power_engines/src/autoforge_power_engines/base.py:117-245`, `rag/engine.py:86`; `composition_root.py:546-551`. |
| `OpenAICompatibleProviderAdapter._sync_request` uses synchronous `urllib.request.urlopen` | **Verified in existing source** | `packages/ai_infrastructure/src/autoforge_ai_infrastructure/adapters/openai_compatible.py:89-111`. |
| `AutoForgeApiService` generates `exec-int-...` / `proj-...` and synthetic `act_understand`/`act_plan` | **Verified in existing source** | `apps/api/src/autoforge_api/service.py:2048-2106`. |
| `DefaultProjectInitializer.initialize` & `Kernel.submit_request` mint new `project.id` & `correlation_id` | **Verified in existing source** | `packages/kernel/src/autoforge_kernel/request_intake.py:145`; `kernel.py:340`. |
| `PowerEngineContext` mints independent `pe-exec-...` `execution_id` | **Verified in existing source** | `packages/power_engines/src/autoforge_power_engines/base.py:76`. |
| Unified `{execution_id, project_id, correlation_id}` propagation across Kernel, PowerEngine, MLX, tools, artifacts | **Required implementation change** | Must update `service.py`, `request_intake.py`, `kernel.py`, `capability_router.py`, `power_engines/base.py`, `openai_compatible.py` in M1a/M1b. |
| `JournalWriterThread`, `UiEventStore`, `ExecutionSnapshotBuilder`, `CancellationToken`, `fetch()` SSE, `DesktopSupervisor` | **Required implementation change** | Not yet implemented; scheduled for M1a–M8. |
| `PyWebView` + `mlx` `.app` bundling reliability | **Unverified** | Dependencies absent from `requirements.lock`; deferred to Gate M7a empirical packaging spike. |

---

## 3. Seven-Document Consistency Matrix

| Topic | `GATE_0_FREEZE` | `UI_REQUIREMENTS` | `EVENT_DRIVEN_UI` | `MAC_DESKTOP` | `ACCEPTANCE_CONTRACTS` | `ROADMAP` | `RISK_PLAN` | Consistent? |
|---|---|---|---|---|---|---|---|---|
| **Orchestrator & MLX Topology** | §1 | `UI-REQ-02`, `04` | §1 | §1 | `AC-21-01`, `11` | M1–M10 | `R-21-01` | **YES** |
| **Single-DB Snapshot (`ui_events.db`)** | §2, §7 | — | §1, §2.4 | — | `AC-21-04` | M1b | `R-21-03` | **YES** |
| **`JournalWriterThread` + Overflow/Fail-Closed** | §5.1–5.4 | `UI-REQ-08` | §3 | §3 | `AC-21-02`, `03` | M1a | `R-21-03` | **YES** |
| **Dual-Context Cancellation (`CANCELLING != CANCELLED`)** | §2, §9 | `UI-REQ-07` | §2.2 | §3 | `AC-21-05`, `09` | M1b, M6 | `R-21-04`, `08` | **YES** |
| **Explicit `cursor_mode` & `min_ret - 1`** | §5.5 | — | §2.3 | — | `AC-21-04` | M1b, M2 | `R-21-03` | **YES** |
| **Subscriber Backpressure Lifecycle** | §6 | — | §2.3 | — | `AC-21-03` | M1b, M6 | `R-21-07` | **YES** |
| **WKWebView 11-Directive CSP & Content Safety** | §11 | `UI-REQ-09` | §2.1, §5 | §6 | `AC-21-15` | M1b, M3, M7b | `R-21-06` | **YES** |
| **PowerEngine Typing & Shared Fixtures** | §10 | `UI-REQ-03` | §4 | — | `AC-21-07`, `08` | M1a, M2 | — | **YES** |

---

## 4. Gate 0.1 Acceptance Criteria (`G0.1-01` – `G0.1-24`)

| ID | Status | Evidence |
|---|---|---|
| `G0.1-01` | **PASS** | `UiEventStore` WAL `BEGIN DEFERRED` single-DB consistency boundary (`GATE_0_FREEZE` §7). |
| `G0.1-02` | **PASS** | `RuntimeStateManager` excluded from snapshot reconstruction (`GATE_0_FREEZE` §7.1). |
| `G0.1-03` | **PASS** | Dual-context `CancellationToken` covers async, threads, MLX HTTP, and subprocesses (`GATE_0_FREEZE` §9). |
| `G0.1-04` | **PASS** | `CANCELLING != CANCELLED`; `PROJECT_CANCELLED` only after stop & cleanup (`GATE_0_FREEZE` §9.2). |
| `G0.1-05` | **PASS** | `JournalWriterThread` + bounded queue (`4096`) + explicit overflow/failure semantics (`GATE_0_FREEZE` §5.1, §5.3). |
| `G0.1-06` | **PASS** | 6-state lifecycle guarantees `conn.commit()` before SSE fan-out (`GATE_0_FREEZE` §5.2). |
| `G0.1-07` | **PASS** | Dedicated `JournalWriterThread` + bounded queue prevents Uvicorn loop starvation (`GATE_0_FREEZE` §5.1). |
| `G0.1-08` | **PASS** | WAL, `synchronous=NORMAL`, `busy_timeout=5000`, `wal_autocheckpoint=1000` justified (`GATE_0_FREEZE` §5.4). |
| `G0.1-09` | **PASS** | Explicit `cursor_mode=global|execution` and `Last-Event-ID` prefix contract (`GATE_0_FREEZE` §5.5). |
| `G0.1-10` | **PASS** | Exact `C < min_ret - 1` vs `C == min_ret - 1` boundary math (`GATE_0_FREEZE` §5.5). |
| `G0.1-11` | **PASS** | Mismatched cursor modes return `400 Bad Request` (`GATE_0_FREEZE` §5.5). |
| `G0.1-12` | **PASS** | Complete 11-directive CSP, `WKNavigationDelegate` lock, and API guards (`GATE_0_FREEZE` §11). |
| `G0.1-13` | **PASS** | Zero `innerHTML`, safe Markdown, `<iframe sandbox="">`, user-initiated execution (`GATE_0_FREEZE` §11.2). |
| `G0.1-14` | **PASS** | Token generation, lifetime, shutdown invalidation, closure scope, JS trust boundary (`GATE_0_FREEZE` §11.2). |
| `G0.1-15` | **PASS** | `QueueFull` drains slow subscriber and emits `resync_required` (`GATE_0_FREEZE` §6). |
| `G0.1-16` | **PASS** | Complete `CONNECTED -> OVERFLOW_DETECTED -> RESYNC_REQUIRED -> DISCONNECTED -> SNAPSHOT_RESYNC -> RECONNECTED` lifecycle (`GATE_0_FREEZE` §6). |
| `G0.1-17` | **PASS** | All 10 PowerEngine event types mapped with preserved metadata (`GATE_0_FREEZE` §10.1). |
| `G0.1-18` | **PASS** | Unknown PowerEngine events map to `SYSTEM_EVENT` (`unmapped_engine_event`) (`GATE_0_FREEZE` §10.1). |
| `G0.1-19` | **PASS** | Versioned `projection_version: 1` + shared `tests/fixtures/phase21_projection_fixtures.json` (`GATE_0_FREEZE` §10.3). |
| `G0.1-20` | **PASS** | All original Gate 0 decisions (A–E, P0/P1/P2) preserved intact (`GATE_0_FREEZE` §1–§2). |
| `G0.1-21` | **PASS** | All 7 Phase 21 documents cross-checked and aligned (§3 consistency matrix). |
| `G0.1-22` | **PASS** | Zero production code or inference config modified. |
| `G0.1-23` | **PASS** | Zero commits or pushes performed. |
| `G0.1-24` | **PASS** | M1a/M1b implementation has not started. |

---

## 5. Remaining-Risk Register

1. **Unmeasured Journal Throughput (`R-21-03`):** `< 2ms` p99 persistence and `>= 500 events/sec` are unmeasured targets until M1a/M9 Apple Silicon benchmarking.
2. **Gate M7a Packaging Spike (`R-21-05`):** `pywebview`, `pyobjc`, and `pyinstaller` are not yet in `requirements.lock`; relocatable `.venv` vs `PyInstaller --onedir` with `mlx`/`mlx-metal` requires empirical validation in M7a.
3. **In-Flight `urlopen()` MLX Latency (`R-21-04`):** Cancelling during an active MLX request waits up to `read_timeout` (60s) before thread cleanup completes, as `urllib.request` cannot abort mid-flight.

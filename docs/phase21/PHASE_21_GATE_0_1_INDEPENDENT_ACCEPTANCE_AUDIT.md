# PHASE 21 — GATE 0.1 INDEPENDENT ARCHITECTURAL ACCEPTANCE AUDIT

**Date:** November 28, 2026  
**Auditor Role:** Independent Principal Software Architect, Distributed Systems Engineer, Backend Reliability Engineer, macOS Desktop Architect, and Security Auditor  
**Scope:** Adversarial acceptance audit of `docs/phase21/` (8 documents) against actual `AutoForge-AI-OS` repository source.  
**Constraint:** Read-only audit. Zero production source edits, zero architecture document edits, zero dependency changes, zero commits/pushes.

---

## 1. Executive Verdict

**VERDICT: `CONDITIONAL PASS — DOCUMENTATION CORRECTIONS REQUIRED`**

The reconciled Phase 21 architecture in `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` is **fundamentally sound** and resolves the seven major blockers from the initial challenge (authenticated `fetch()` SSE, dedicated `JournalWriterThread` + SQLite WAL `UiEventStore`, single-DB WAL snapshot consistency, dual-context cooperative cancellation, explicit `cursor_mode` + `min_ret - 1` math, subscriber backpressure lifecycle, attach-only MLX on `:19801`, and 11-directive WKWebView CSP).

However, **four specific documentation/contract gaps** were uncovered by adversarial source inspection and cannot be left ambiguous before M1a/M1b implementation authorization:
1. **`PROJECT_CANCELLING` is referenced in Freeze §9.2 but does not exist in `autoforge_events.event_types.EventType`** (and would raise `CanonicalTransportError` in `canonical_adapter.py` unless explicitly added to both domain and transport vocabularies, or mapped to an existing `EventType` with substate metadata).
2. **In-memory `observability_degraded` / `failed_persistence_alerts` (`maxlen=200`) does not survive API crash/restart**, meaning `ui_events.db` would falsely report `observability_degraded=False` after a restart following event loss or an incomplete `3.0s` shutdown drain; additionally, waiting for "3 consecutive critical persistence failures" risks losing up to 2 critical lifecycle/approval events before halting.
3. **HTML preview `<iframe sandbox="">` transport mechanism (`srcdoc` vs. `/api/artifacts/{id}/preview`)** is unspecified under `frame-src 'self'`.
4. **Shared projection fixture file (`tests/fixtures/phase21_projection_fixtures.json`) does not yet exist** and must be explicitly gated as an M2/M1b artifact with non-trivial state-transition coverage.

---

## 2. Scope and Methodology

- **Documents Inspected (`docs/phase21/`):**
  1. `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`
  2. `PHASE_21_GATE_0_1_FINAL_CORRECTION_REPORT.md`
  3. `PHASE_21_UI_REQUIREMENTS.md`
  4. `PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md`
  5. `PHASE_21_MAC_DESKTOP_ARCHITECTURE.md`
  6. `PHASE_21_ACCEPTANCE_CONTRACTS.md`
  7. `PHASE_21_IMPLEMENTATION_ROADMAP.md`
  8. `PHASE_21_RISK_AND_VALIDATION_PLAN.md`
  *(Plus `PHASE_21_INDEPENDENT_ARCHITECTURAL_CHALLENGE.md` for P0/P1 traceability.)*
- **Source Files Inspected:**
  - `apps/api/src/autoforge_api/{server.py,service.py,auth.py,redaction.py,runtime_manager.py}`
  - `packages/kernel/src/autoforge_kernel/{kernel.py,orchestration.py,request_intake.py}`
  - `packages/composition/src/autoforge_composition/{composition_root.py,event_bus_adapter.py,capability_router.py,execution_wiring.py}`
  - `packages/event_platform/src/autoforge_event_platform/{core/event_bus.py,adapter/canonical_adapter.py}`
  - `packages/events/src/autoforge_events/event_types.py`
  - `packages/power_engines/src/autoforge_power_engines/base.py`
  - `packages/ai_infrastructure/src/autoforge_ai_infrastructure/adapters/openai_compatible.py`
- **Git Status:** Inspected before and after audit; working tree preserved identically.

---

## 3. Seven Reconciliation-Area Findings

1. **Snapshot Consistency (Area A):** `UiEventStore` (`ui_events.db`) is cleanly isolated as the sole source for `ExecutionSnapshot` under SQLite WAL `BEGIN DEFERRED`; `RuntimeStateManager` (`runtime_state.db`) is excluded, and live child-app runtime info is separated to `/api/projects/{id}/runtime`. The property `Projection(snapshot at W + events after W) == Projection(full ordered event history)` is mathematically achievable once `ExecutionSnapshotBuilder` and `ExecutionProjectionStore` share `projection_version: 1`.
2. **Journal Durability & Critical-Event Loss (Area B):** Dedicated `JournalWriterThread` + bounded queue (`maxsize=4096`) + `conn.commit()` before SSE fan-out prevents Uvicorn loop blocking while preserving ordering. **Gap identified:** `observability_degraded` and `failed_persistence_alerts` are in-memory only, so a crash/restart erases evidence of lost intervals; also, "3 consecutive critical failures" allows 1–2 critical events to be lost before pausing. (See Section 4.)
3. **Cooperative Cancellation (Area C):** Dual-context `CancellationToken` (`threading.Lock` + `threading.Event` + `asyncio.Event`, `ack_event`, `cleanup_complete`) and `CANCELLING != CANCELLED` are well-specified, and limitations of `urllib.request.urlopen()` (`openai_compatible.py:89-137`) and `asyncio.to_thread()` are honestly documented. **Gap identified:** `PROJECT_CANCELLING` is not in `autoforge_events.event_types.EventType`. (See Section 5.)
4. **SSE Replay & Backpressure (Area D):** `cursor_mode=global|execution` and `Last-Event-ID` prefixes (`global:<n>` / `exec:<n>`) eliminate cross-mode confusion. Retention boundary math (`C < min_ret - 1` vs `C == min_ret - 1`) is exact. Backpressure lifecycle (`CONNECTED → OVERFLOW_DETECTED → RESYNC_REQUIRED → DISCONNECTED → SNAPSHOT_RESYNC → RECONNECTED`) is deterministic. (See Section 6.)
5. **PowerEngine Typing & Projection (Area E):** All 10 `PowerEngine._emit_event` types (`base.py:156-245`, `rag/engine.py:86`) are mapped, and unknown types map to `SYSTEM_EVENT` (`unmapped_engine_event`). `tests/fixtures/phase21_projection_fixtures.json` does not exist yet (`NOT FOUND`). (See Section 7.)
6. **Identity Propagation (Area F):** Source inspection confirms `service.py:2048-2050`, `request_intake.py:145`, `kernel.py:340`, and `power_engines/base.py:76` currently mint **independent** IDs. The Freeze honestly classifies unified propagation as `[Required implementation change]`. (See Section 8.)
7. **macOS Desktop Security (Area G):** 11-directive CSP, `WKNavigationDelegate` lock, closure-scoped JS token, `Host`/`Origin` validation, zero `innerHTML`, and `<iframe sandbox="">` are sound. **Gap identified:** HTML preview mechanism (`srcdoc` vs. HTTP preview endpoint) is unspecified. (See Section 9.)

---

## 4. Critical Journal-Loss Analysis

Addressing the 7 explicit audit questions for `JournalWriterThread` (`maxsize=4096`):
1. **When a critical event cannot enter the queue (`queue.Full`):** `put_nowait()` raises `queue.Full` immediately (non-blocking). The event is recorded in `failed_persistence_alerts` (`maxlen=200`), `missing_event_count` increments, and `observability_degraded = True`.
2. **How the system knows which event was lost:** `failed_persistence_alerts` stores `(event_id, execution_id, event_type, occurred_at, failure_reason)` in memory.
3. **Can the event be recovered or reconstructed?** **No.** Once shed or rejected on `QueueFull`, the event is lost from `ui_events.db` (though core project state may still exist in `RuntimeStateManager`).
4. **Can execution continue while durable history is incomplete?** Freeze §5.3 allows execution to continue for non-critical shedding and pauses only after "3 consecutive critical persistence failures."
5. **Can the UI display an apparently complete timeline when critical events are missing?** **Yes, across a restart — this is a gap.** Because `observability_degraded` and `failed_persistence_alerts` are in-memory only, an API crash/restart after event loss leaves `ui_events.db` without a durable gap marker.
6. **Recovery after writer-thread crash or SQLite failure:** Restarting `JournalWriterThread` resumes writes, but missing intervals remain unrecoverable.
7. **Process termination before 3.0s shutdown drain completes:** Unflushed events in the queue are lost; logging to stderr/file does not mark `ui_events.db` as incomplete on next launch.

**Minimum Safe Recommendation:**
- Persist a durable `degradation_events` / `journal_gaps` row (or `execution_degraded` flag in `ui_events.db` on recovery/startup after unclean shutdown) whenever any event is shed/lost, **and** pause/halt new execution scheduling on the **first** failed critical lifecycle/approval/terminal event rather than after 3 failures.

---

## 5. Cancellation Correctness Analysis

- **Synchronization:** `CancellationToken` uses `threading.Lock` protecting `state` (`ACTIVE -> CANCELLING -> CANCELLED | FAILED`), `threading.Event` (`_thread_flag`), `asyncio.Event` (`_async_flag`), `ack_event`, and `cleanup_complete`. This safely bridges Uvicorn's loop and `asyncio.to_thread()` workers.
- **Race & Double-Cleanup Prevention:** `cancel(reason)` transitions `ACTIVE -> CANCELLING` atomically under `_lock`; repeated calls are idempotent. Stage checkpoints (`token.is_cancelled()`) prevent new stages from starting once `CANCELLING` is entered.
- **MLX & Thread Honesty:** `OpenAICompatibleProviderAdapter._sync_request()` (`openai_compatible.py:89-111`) uses synchronous `urllib.request.urlopen(req, timeout=timeout)`. The Freeze accurately states that `Task.cancel()` does **not** abort an in-flight `urlopen()` or external MLX generation; it bounds the wait via `read_timeout=60s`, discards any late response, and reaps owned subprocess process groups (`SIGTERM` -> `3.0s` -> `SIGKILL`) without touching external MLX.
- **Gap:** `PROJECT_CANCELLING` (`GATE_0_FREEZE` §9.2) is **not** in `autoforge_events.event_types.EventType` (`packages/events/src/autoforge_events/event_types.py`).

---

## 6. SSE Replay and Backpressure Analysis

- **Retention Boundary Math:**
  - `C < min_ret - 1` (e.g., `min_ret=100`, `C=98`, event `99` missing) -> `resync_required` (`window_expired`). **Verified mathematically sound.**
  - `C == min_ret - 1` (e.g., `min_ret=100`, `C=99`) -> valid replay starting at `100`. **Verified mathematically sound.**
  - `C == min_ret` -> valid replay starting at `min_ret + 1`. **Verified.**
  - `C == max_ret` -> valid, 0 replayed events, live tailing. **Verified.**
  - `C > max_ret` -> `resync_required` (`cursor_ahead_of_store`). **Verified.**
- **Cursor Mode Separation:** `cursor_mode=global` (`global:<seq>`) vs `cursor_mode=execution` (`exec:<exec_seq>`) with `400 Bad Request` on `Last-Event-ID` or `after_seq` mismatch prevents cross-mode confusion.
- **Backpressure:** `QueueFull` on per-subscriber `asyncio.Queue(maxsize=1000)` sets `overflow_flag`, drains the queue, sets `resync_event`, emits `resync_required` (`snapshot_required: true`), and disconnects cleanly. Cannot silently produce an incomplete timeline.

---

## 7. PowerEngine Event and Projection Analysis

- **PowerEngine Emissions Verified in Source:** `packages/power_engines/src/autoforge_power_engines/base.py:156-245` and `rag/engine.py:86` emit the exact 10 event types listed in Freeze §10.1 (`POWER_ENGINE_STARTED`, `STAGE_<X>_STARTED`, `STAGE_<X>_COMPLETED`, `STAGE_<X>_FAILED`, `RISK_DETECTED`, `APPROVAL_REQUIRED`, `APPROVAL_GRANTED`, `EXECUTION_RESUMED`, `KNOWLEDGE_INGESTION_COMPLETED`, `POWER_ENGINE_COMPLETED`).
- **Unknown Events:** Mapped to `EventType.SYSTEM_EVENT` (`"system_event"` exists at `event_types.py:548`) with `telemetry_kind="unmapped_engine_event"`, preserving `original_event_type` and redacted payload without fabricating lifecycle transitions.
- **Shared Fixtures:** `tests/fixtures/phase21_projection_fixtures.json` does **not** exist yet (`NOT TESTED`). Its creation and coverage of non-trivial transitions (interleaved runs, out-of-order gaps, `CANCELLING -> CANCELLED/FAILED`, `observability_degraded`) must be gated in M1b/M2.

---

## 8. Identity Propagation Source Matrix

| Identifier / Boundary | Source Location | Current Source Behavior | Classification |
|---|---|---|---|
| API `execution_id`, `proj_id`, `trace_id` | `apps/api/src/autoforge_api/service.py:2048-2050` | Mints `exec-int-...`, `proj-...`, `trace-...`. | **Verified in existing source** |
| Kernel `project.id` | `packages/kernel/src/autoforge_kernel/request_intake.py:145` | `Project(...)` mints a new `uuid4()` `project.id`, ignoring `request.configuration["project_id"]`. | **Verified in existing source** (regeneration) |
| Kernel `correlation_id` | `packages/kernel/src/autoforge_kernel/kernel.py:340` | Calls `identifier_generator.generate_correlation_id()` unconditionally. | **Verified in existing source** (regeneration) |
| Router `project_id` | `packages/composition/src/autoforge_composition/capability_router.py:172, 312` | Propagates `project_id` into `CustomerProjectSpecification.custom_parameters`; does not propagate `execution_id` or `correlation_id`. | **Verified in existing source** (partial) |
| `PowerEngineContext.execution_id` | `packages/power_engines/src/autoforge_power_engines/base.py:76, 177` | Mints independent `pe-exec-...`; `_emit_event` omits `correlation_id` and API `execution_id`. | **Verified in existing source** (regeneration) |
| `OpenAICompatibleProviderAdapter` | `packages/ai_infrastructure/.../openai_compatible.py:173` | No `execution_id`/`correlation_id` telemetry context or `BaseEvent` emission. | **Verified in existing source** (absent) |
| Unified `{execution_id, project_id, correlation_id}` end-to-end | All above + `UiEventStore` + `ExecutionProjectionStore` | Proposed contract in Freeze §4.1–4.2. | **Required implementation change** |

---

## 9. macOS Security Analysis

- **CSP:** 11 directives in Freeze §11.1 (`default-src 'self'`, `script-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, etc.) block inline scripts and remote CDNs.
- **Same-Origin Trust Boundary:** Closure-scoped token in `api-client.js` / `event-stream-client.js` is accessible to any JS executing in the trusted page origin; mitigated by `script-src 'self'` and zero `innerHTML` for untrusted content.
- **HTML Preview Gap:** Freeze §11.1–11.2 specifies `frame-src 'self'` and `<iframe sandbox="">` (empty `sandbox` blocks scripts and same-origin access), but does not specify whether previews use `srcdoc` or `/api/artifacts/{id}/preview` (which would also need `Content-Security-Policy: default-src 'none'; sandbox` + `X-Content-Type-Options: nosniff`).
- **Runtime Enforcement:** Documented CSP and `WKNavigationDelegate` rules are **not yet tested** (`NOT TESTED`); executable WebKit/API tests are required in M1b/M3/M7b.

---

## 10. Desktop Architecture Feasibility Assessment

- **Native macOS Capabilities:** `PyWebView` (`WKWebView` Cocoa backend) supports native macOS traffic-light chrome, resizing/fullscreen, menus, `NSOpenPanel`/`NSSavePanel`, drag-and-drop, light/dark appearance, and `Cmd+Q` lifecycle hooks, while saving ~150–300 MB RAM vs. Electron on the 24 GB M6 Mac mini.
- **MLX Compatibility:** **ATTACH-ONLY** supervision on `http://127.0.0.1:19801/v1` (`mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`) preserves the frozen inference environment without spawning or killing external MLX processes.
- **Packaging Unknown:** `pywebview`, `pyobjc`, and `pyinstaller` are **not** in `requirements.lock` (`NOT VERIFIED`); Gate M7a empirical spike is properly scheduled before M7b/M8.

---

## 11. Previous P0/P1 Traceability Matrix

| Finding | Original Severity | Resolution in Current Freeze | Evidence | Verdict |
|---|---|---|---|---|
| **P0-1: `EventSource` auth incompatibility** | P0 | `fetch()` + `ReadableStream` + `Authorization: Bearer` + `Last-Event-ID` | Freeze §6; `event-stream-client.js` spec | **Resolved (Design) — Pending M2 Impl** |
| **P0-2: In-memory/bypassed `EventHistoryStore`** | P0 | `JournalWriterThread` + SQLite WAL `ui_events.db` + commit-before-delivery | Freeze §5 (gap on durable crash-gap marker) | **Partially Resolved (See §4 / §15)** |
| **P0-3: Cross-loop `asyncio.run()` hazard** | P0 | `execute_intent_pipeline_async()` on Uvicorn loop + `asyncio.to_thread()` | Freeze §8 | **Resolved (Design) — Pending M1b Impl** |
| **P0-4: Dropped PowerEngine & missing MLX/tool events** | P0 | Lift 10 PowerEngine types + `SYSTEM_EVENT` unmapped; MLX/tool `BaseEvent`s; remove synthetic `act_understand`/`act_plan` | Freeze §10 | **Resolved (Design) — Pending M1a Impl** |
| **P0-5: ID mismatch & non-aborting cancel** | P0 | Unified IDs + dual-context `CancellationToken` + `CANCELLING != CANCELLED` | Freeze §4, §9 (gap: `PROJECT_CANCELLING` enum) | **Partially Resolved (See §5 / §15)** |
| **P0-6: Ephemeral `workspace_root`** | P0 | `AUTOFORGE_DATA_DIR=~/Library/Application Support/AutoForge` | Freeze §12 | **Resolved (Design) — Pending M1a Impl** |
| **P0-7: Wildcard CORS (`*`)** | P0 | Remove `*`; `Host`/`Origin` validation + 11-directive CSP | Freeze §11 | **Resolved (Design) — Pending M1b Impl** |
| **P1-1: `PyWebView`/packaging deps missing** | P1 | Mandatory Gate M7a empirical spike | Freeze §12; Roadmap M7a | **Converted to M7a Gate (Unverified)** |
| **P1-2: `create_server()` backward compat** | P1 | Thin `uvicorn.Server` wrapper + `create_app()` | Freeze §8 | **Resolved (Design) — Pending M1b Impl** |
| **P1-3: Snapshot-vs-stream race** | P1 | Single-DB `ui_events.db` WAL `BEGIN DEFERRED` at `W` | Freeze §2, §7 | **Resolved (Design) — Pending M1b Impl** |
| **P1-4: MLX ownership ambiguity** | P1 | Strict **ATTACH-ONLY** supervision (Decision D) | Freeze §2, §12 | **Resolved (Design) — Pending M7b Impl** |
| **P1-5: Unbounded in-memory caches** | P1 | Bounded `deque(maxlen=2000)` / LRU 200 | Freeze §8 | **Resolved (Design) — Pending M1b Impl** |
| **P1-6: WKWebView token injection** | P1 | `evaluate_js()` into closure-scoped JS memory | Freeze §11.2 | **Resolved (Design) — Pending M7b Impl** |

---

## 12. `G0.1-01` Through `G0.1-24` Evidence Classifications

| ID | Classification | Notes |
|---|---|---|
| `G0.1-01` | `VERIFIED — DOCUMENT` | Single-DB `ui_events.db` WAL `BEGIN DEFERRED` boundary specified; implementation & tests `NOT TESTED`. |
| `G0.1-02` | `VERIFIED — DOCUMENT` | `RuntimeStateManager` excluded from `/snapshot`. |
| `G0.1-03` | `VERIFIED — DOCUMENT` | Dual-context `CancellationToken` specified; runtime behavior `NOT TESTED`. |
| `G0.1-04` | `VERIFIED — DOCUMENT` | `CANCELLING != CANCELLED` specified (minor `PROJECT_CANCELLING` enum gap). |
| `G0.1-05` | `VERIFIED — DOCUMENT` | `JournalWriterThread` + bounded queue (`4096`) specified; crash-durable gap marker needs addition. |
| `G0.1-06` | `VERIFIED — DOCUMENT` | 6-state commit-before-delivery specified; `NOT TESTED`. |
| `G0.1-07` | `VERIFIED — DOCUMENT` | Dedicated `JournalWriterThread` avoids Uvicorn loop blocking; benchmark `NOT TESTED`. |
| `G0.1-08` | `VERIFIED — DOCUMENT` | WAL, `synchronous=NORMAL`, `busy_timeout=5000` justified. |
| `G0.1-09` | `VERIFIED — DOCUMENT` | `cursor_mode=global|execution` + `Last-Event-ID` prefixes specified. |
| `G0.1-10` | `VERIFIED — DOCUMENT` | `C < min_ret - 1` vs `C == min_ret - 1` math verified. |
| `G0.1-11` | `VERIFIED — DOCUMENT` | Mismatched mode -> `400 Bad Request` specified. |
| `G0.1-12` | `VERIFIED — DOCUMENT` | 11-directive CSP + `WKNavigationDelegate` specified; runtime enforcement `NOT TESTED`. |
| `G0.1-13` | `VERIFIED — DOCUMENT` | Safe Markdown + `<iframe sandbox="">` specified (preview transport needs clarification). |
| `G0.1-14` | `VERIFIED — DOCUMENT` | Token lifecycle & same-origin JS trust boundary documented. |
| `G0.1-15` | `VERIFIED — DOCUMENT` | `QueueFull` slow-consumer handling specified; `NOT TESTED`. |
| `G0.1-16` | `VERIFIED — DOCUMENT` | 6-step backpressure lifecycle specified; `NOT TESTED`. |
| `G0.1-17` | `VERIFIED — SOURCE` & `VERIFIED — DOCUMENT` | All 10 PowerEngine types verified in `base.py`/`rag/engine.py` and mapped in Freeze §10.1. |
| `G0.1-18` | `VERIFIED — SOURCE` & `VERIFIED — DOCUMENT` | `EventType.SYSTEM_EVENT` verified in `event_types.py:548`; unmapped handling specified. |
| `G0.1-19` | `NOT TESTED` | Fixture path specified in docs, but `tests/fixtures/phase21_projection_fixtures.json` does not exist yet. |
| `G0.1-20` | `VERIFIED — DOCUMENT` | All Gate 0 Decisions A–E intact. |
| `G0.1-21` | `VERIFIED — DOCUMENT` | All 8 `docs/phase21/` docs inspected and aligned. |
| `G0.1-22` | `VERIFIED — SOURCE` | `git status --short` confirms zero production code/inference changes. |
| `G0.1-23` | `VERIFIED — SOURCE` | Zero commits/pushes performed. |
| `G0.1-24` | `VERIFIED — SOURCE` | M1a/M1b not started. |

**Summary Counts:** 20 `VERIFIED — DOCUMENT` (2 of which also `VERIFIED — SOURCE`), 3 `VERIFIED — SOURCE` (`G0.1-22`–`24`), 1 `NOT TESTED` (`G0.1-19`; plus runtime tests for `G0.1-01`–`18` remain `NOT TESTED` until M1–M9). Zero `FAILED`.

---

## 13. Cross-Document Consistency Findings

All 8 documents in `docs/phase21/` are mutually consistent on orchestrator preservation, attach-only MLX (`127.0.0.1:19801/v1`), single-DB `ui_events.db` snapshots, `JournalWriterThread`, dual-context cancellation, `cursor_mode=global|execution`, backpressure lifecycle, and 11-directive CSP. `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` controls in case of any ambiguity.

---

## 14. Unresolved Risks and Implementation Constraints

1. **Journal Throughput Unmeasured (`R-21-03`):** `< 2ms` p99 persistence and `>= 500 events/sec` require M1a/M9 Apple Silicon benchmarking.
2. **PyWebView + MLX Packaging (`R-21-05`):** Unverified until Gate M7a spike.
3. **In-Flight `urlopen()` MLX Latency (`R-21-04`):** Cancellation waits up to `read_timeout` (60s) if MLX is mid-generation.

---

## 15. Exact Documentation Corrections Required Before M1a Authorization

1. **`PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` §9.2 & §10.1:** Explicitly specify whether `EventType.PROJECT_CANCELLING` is added to `autoforge_events.event_types.EventType` and `autoforge_event_platform` transport mapping, or whether cancellation-in-progress uses an existing `EventType` (`PROJECT_UPDATED` / `EXECUTION_UPDATED` with `metadata={"lifecycle_substate": "cancelling"}`). *(Acceptance test: `CanonicalEventBus.publish()` succeeds without `CanonicalTransportError` when emitting cancelling state).*
2. **`PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` §5.3:** Add a durable `journal_gaps` / `execution_degraded` record in `ui_events.db` (and startup unclean-drain detection) so `observability_degraded` survives API crash/restart, and tighten critical-event failure policy to pause at the next safe checkpoint on the **first** critical persistence failure. *(Acceptance test: simulate `QueueFull`/write failure, restart API, assert `/snapshot` still reports `observability_degraded=True`).*
3. **`PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` §11.1–11.2:** Specify that HTML previews use `<iframe sandbox="" srcdoc="...">` (or a dedicated `/api/artifacts/{id}/preview` endpoint returning `Content-Security-Policy: default-src 'none'; sandbox` and `X-Content-Type-Options: nosniff`). *(Acceptance test: WebKit E2E test confirming `<script>` inside generated HTML cannot execute or call `/api/*`).*
4. **`PHASE_21_IMPLEMENTATION_ROADMAP.md` (M1b/M2):** Explicitly gate creation of `tests/fixtures/phase21_projection_fixtures.json` with non-trivial transition cases (interleaved concurrent runs, out-of-order gaps, `CANCELLING -> CANCELLED/FAILED`, `observability_degraded`). *(Acceptance test: both `pytest` and JS test runner pass 100% of shared fixtures).*

---

## 16. Final Gate 0.1 Acceptance Decision

**`CONDITIONAL PASS — DOCUMENTATION CORRECTIONS REQUIRED`**

M1a/M1b implementation is **not** authorized until the 4 targeted documentation corrections in Section 15 are applied to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` and `PHASE_21_IMPLEMENTATION_ROADMAP.md`.

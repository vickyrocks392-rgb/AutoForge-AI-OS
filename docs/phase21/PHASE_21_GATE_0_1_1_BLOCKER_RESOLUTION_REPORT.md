# PHASE 21: GATE 0.1.1 — FINAL BLOCKER RESOLUTION REPORT

**Date:** November 28, 2026  
**Gate:** 0.1.1 — Resolution of the Four Independent Audit Blockers  
**Authoritative Freeze:** `docs/phase21/PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`  
**Disposition:** `READY FOR FINAL INDEPENDENT ACCEPTANCE` (Documentation-only; M1a/M1b remain unauthorized)

---

## 1. Blocker-by-Blocker Resolution

### Blocker 1 — `PROJECT_CANCELLING` Event Contract
- **Original Blocker:** `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` §9.2 specified emitting `PROJECT_CANCELLING`, which did not exist in `autoforge_events.event_types.EventType` or `autoforge_event_platform.models.event.EventType` and would raise `CanonicalTransportError` in `resolve_transport_event_type()`.
- **Source Findings:** Inspected `packages/events/src/autoforge_events/event_types.py:515-549`, `packages/event_platform/src/autoforge_event_platform/models/event.py:210-223`, and `packages/event_platform/src/autoforge_event_platform/adapter/canonical_adapter.py:123-150`. Both enums already share all 14 `PROJECT_*` values (`project.planning`, `project.running`, `project.completing`, etc.), and `resolve_transport_event_type()` maps `event_type.value` 1:1.
- **Final Architectural Decision (Option A):** Define `PROJECT_CANCELLING = "project.cancelling"` consistently in both `autoforge_events.event_types.EventType` and `autoforge_event_platform.models.event.EventType` (plus `SchemaRegistry` if registered), preserving 1:1 round-trip fidelity in `to_transport_event()` / `from_transport_event()`.
- **Document Sections Changed:** Freeze §9.2 item 4; Roadmap M1a; Acceptance `AC-21-05`.

### Blocker 2 — Durable Journal Gap and First-Failure Contract
- **Original Blocker:** Relying on in-memory `observability_degraded` and `failed_persistence_alerts` (`maxlen=200`) did not survive API crashes/restarts, and pausing only after "3 consecutive critical persistence failures" risked losing up to 2 critical events.
- **Technical Analysis:** A database that is already unavailable (`QueueFull`, locked, `ENOSPC`, or corrupted) cannot be relied upon to record its own failure marker.
- **Final Architectural Decision:**
  - **Reserved Critical Capacity:** `JournalWriterThread` queue (`maxsize=4096`) reserves the top 10% (`410` slots; threshold `3686`) exclusively for Critical Events (`PROJECT_*`, `EXECUTION_*`, `APPROVAL_*`, `FAILURE_DETECTED`, `RECOVERY_*`, `ARTIFACT_CREATED`). Informational telemetry (`mlx_inference`, `tool_call`, `STAGE_*`) sheds only at `>= 3686` and immediately marks `observability_degraded = True`.
  - **First Critical Persistence Failure:** On the **very first** critical failure (`QueueFull` or SQLite error), immediately set `observability_degraded = True`, write an atomic emergency recovery sidecar (`<data_root>/.autoforge/journal_degraded.json` via temp-file + `fsync` + `os.replace`, `< 1 KB` — emergency metadata only, never a second event authority), broadcast `event: observability_degraded`, and **block execution progression at the next safe checkpoint**. Terminal `PROJECT_FINISHED` / normal completion is strictly forbidden when critical events are unpersisted.
  - **Startup Reconciliation & Incomplete Drain:** On startup, `UiEventStore` checks `journal_degraded.json`, leftover `active_journal_session` markers (from `SIGKILL` or incomplete `3.0s` `drain_and_close()`), and SQLite WAL recovery status, persisting `incomplete_history = True` in `ui_events.db` (`journal_health`) so restarts visibly mark incomplete timelines. New executions resume only after a SQLite write/commit health check passes; historical affected executions remain flagged permanently.
- **Document Sections Changed:** Freeze §5.3; Event-Driven UI §3; Acceptance `AC-21-03`; Roadmap M1a; Risk `R-21-03`.

### Blocker 3 — HTML Preview Transport and Security
- **Original Blocker:** Freeze §11.1–11.2 specified `frame-src 'self'` and `<iframe sandbox="">` without defining the HTML preview transport.
- **Final Architectural Decision (Option A — Sandboxed `srcdoc` Preview):** UI fetches HTML artifact text via authenticated `fetch()` (`GET /api/artifacts/{id}/content`) and renders it inside `<iframe sandbox="" srcdoc="...">` (empty `sandbox` attribute: zero `allow-scripts`, `allow-same-origin`, `allow-forms`, `allow-popups`). No `/api/artifacts/{id}/preview` endpoint is exposed. The iframe runs in an opaque `null` origin with zero access to `window.parent`, `localStorage`, cookies, local `/api/*`, or the closure-scoped Bearer token.
- **Document Sections Changed:** Freeze §11.2; Event-Driven UI §5; Mac Desktop §6; Acceptance `AC-21-15`; Roadmap M3; Risk `R-21-06`.

### Blocker 4 — Shared Projection Fixture Implementation Gate
- **Original Blocker:** `tests/fixtures/phase21_projection_fixtures.json` did not exist and was not explicitly gated in the Roadmap.
- **Final Architectural Decision:** Explicitly gated in **M1b** (creation + Python `ExecutionSnapshotBuilder` verification) and **M2** (JS `ExecutionProjectionStore` 100% parity verification; **blocking gate before M3**). Schema `fixture_schema_version = 1`, `event_schema_version = 1`, `projection_version = 1`, covering all 8 required scenarios (happy path, duplicates, out-of-order gaps, `PROJECT_CANCELLING` + cleanup failure, retry/recovery, unknown PowerEngine `SYSTEM_EVENT`, `[REDACTED]` preservation, and watermark `W` replay equivalence).
- **Document Sections Changed:** Freeze §10.3; Roadmap M1b & M2; Acceptance `AC-21-07`.

---

## 2. Cross-Document Consistency Verification

All 8 Phase 21 documents (`PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`, `PHASE_21_GATE_0_1_FINAL_CORRECTION_REPORT.md`, `PHASE_21_UI_REQUIREMENTS.md`, `PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md`, `PHASE_21_MAC_DESKTOP_ARCHITECTURE.md`, `PHASE_21_ACCEPTANCE_CONTRACTS.md`, `PHASE_21_IMPLEMENTATION_ROADMAP.md`, `PHASE_21_RISK_AND_VALIDATION_PLAN.md`) were inspected and updated to align strictly to `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`. Zero contradictions remain.

---

## 3. Remaining Implementation Requirements & Risks

- **Implementation Requirements (Not Yet Built):** All M1a–M10 code changes, including `PROJECT_CANCELLING` enum additions, `JournalWriterThread` + `journal_degraded.json` + `journal_health`, `tests/fixtures/phase21_projection_fixtures.json`, `CancellationToken`, `fetch()` SSE, and `DesktopSupervisor`.
- **Remaining Risks:** (1) Unmeasured `JournalWriterThread` / SQLite WAL throughput until M1a/M9 Apple Silicon benchmark; (2) Gate M7a `PyWebView` + `mlx` packaging spike; (3) In-flight `urllib.request.urlopen()` MLX latency up to `read_timeout` (60s) on cancel.

---

## 4. Final Disposition

**`READY FOR FINAL INDEPENDENT ACCEPTANCE`** (M1a and M1b remain unauthorized).

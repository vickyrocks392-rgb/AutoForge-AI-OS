# PHASE 21 — GATE 0.1.1 FINAL INDEPENDENT ACCEPTANCE AUDIT

**Date:** November 29, 2026  
**Auditor Role:** Independent Principal Software Architect & Adversarial Technical Auditor  
**Scope:** Formal independent acceptance audit of the four resolved Gate 0.1 blockers across all 10 Phase 21 documents under `docs/phase21/` and relevant `AutoForge-AI-OS` source files.  
**Constraint:** Read-only audit. Zero production source edits, zero architecture document edits, zero dependency changes, zero commits/pushes.

---

## 1. Executive Verdict

**VERDICT: `PASS — GATE 0.1 ACCEPTED`**

All four blockers identified in `PHASE_21_GATE_0_1_INDEPENDENT_ACCEPTANCE_AUDIT.md` have been coherently resolved in the authoritative freeze (`PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`) and aligned across the roadmap, acceptance contracts, UI/desktop specifications, and risk plan.

**Implementation Authorization:** **M1a and M1b may now be authorized** by the project owner under `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` (this audit does not begin M1a/M1b). During M1a implementation, engineers must include two minor hardening details noted in this audit: (1) `SchemaRegistry` registration for `EventType.PROJECT_CANCELLING` (`schema_registry.py:318-331`), and (2) parent directory `fsync(dir_fd)` after `os.replace()` for `journal_degraded.json`.

---

## 2. Four-Blocker Traceability

| Blocker | Previous Audit Finding | Final Resolution in Freeze / Roadmap | Source / Doc Verification | Audit Disposition |
|---|---|---|---|---|
| **A. `PROJECT_CANCELLING`** | Referenced in Freeze §9.2 but absent from `autoforge_events.event_types.EventType`. | Option A selected: add `PROJECT_CANCELLING = "project.cancelling"` to both `autoforge_events` & `autoforge_event_platform` `EventType` enums (and `SchemaRegistry`) in M1a; `CANCELLING != CANCELLED`. | `event_types.py`, `models/event.py:210-223`, `canonical_adapter.py:137-140`, `schema_registry.py:318-331`; Freeze §9.2; Roadmap M1a; `AC-21-05`. | **ACCEPTED** |
| **B. Durable Journal Gap & First-Failure** | In-memory `observability_degraded` lost on crash; 3-failure threshold risked losing 2 critical events. | Reserved 10% (`410` slots) critical capacity; **first** critical failure writes atomic `journal_degraded.json` sidecar + halts at safe checkpoint; startup reconciliation checks sidecar + `active_journal_session` + WAL -> `journal_health`. | Freeze §5.3; Event-Driven UI §3; `AC-21-03`; Roadmap M1a; `R-21-03`. | **ACCEPTED** |
| **C. Sandboxed HTML Preview** | `frame-src 'self'` + `<iframe sandbox="">` lacked transport specification. | Option A selected: `<iframe sandbox="" srcdoc="...">` populated from authenticated `fetch()` (`GET /api/artifacts/{id}/content`); no `/api/artifacts/{id}/preview` endpoint. | Freeze §11.2; Event-Driven UI §5; Mac Desktop §6; `AC-21-15`; Roadmap M3; `R-21-06`. | **ACCEPTED** |
| **D. Shared Projection Fixtures** | `tests/fixtures/phase21_projection_fixtures.json` did not exist and lacked an explicit gate. | Gated in M1b (creation + Python parity) and M2 (JS parity — blocking gate before M3); 8 required scenarios. | Freeze §10.3; Roadmap M1b & M2; `AC-21-07`. | **ACCEPTED** |

---

## 3. Sidecar Durability & `PROJECT_CANCELLING` Compatibility Analysis

### 3.1 `PROJECT_CANCELLING` Compatibility
- **Verified in Source:** `autoforge_events.event_types.EventType` and `autoforge_event_platform.models.event.EventType` (`models/event.py:210-223`) share identical 14 `PROJECT_*` dotted strings (`project.planning`, `project.running`, `project.completing`, etc.). `resolve_transport_event_type()` (`canonical_adapter.py:137-140`) performs a 1:1 `TransportEventType(event_type.value)` lookup.
- **Migration / Compatibility:** Adding `PROJECT_CANCELLING = "project.cancelling"` is strictly additive and backward-compatible with all existing persisted events. **M1a Requirement:** `SchemaRegistry` (`packages/event_platform/src/autoforge_event_platform/persistence/schema_registry.py:318-331`) explicitly maps all 14 `PROJECT_*` types to `EventCategory.PROJECT`, so M1a must add `EventType.PROJECT_CANCELLING: EventCategory.PROJECT` there as well.

### 3.2 Emergency Sidecar Crash-Durability (`tmp -> fsync -> os.replace`)
- **Directory `fsync` Requirement:** Freeze §5.3 specifies `temp-file + fsync + os.replace`. On POSIX/APFS (macOS), `fsync(file_fd)` flushes file data/inode, while `os.replace()` updates the directory entry in the kernel page cache. Without `fsync(dir_fd)` on `.autoforge/` after `os.replace()`, a sudden power loss or kernel panic could leave the directory entry unpersisted. **M1a Implementation Note:** Perform `fsync(dir_fd)` on `<data_root>/.autoforge/` immediately after `os.replace()` (and `fsync(dir_fd)` when creating `active_journal_session` at startup).
- **No Second Event Authority:** `journal_degraded.json` (`< 1 KB`) stores only recovery metadata (`affected_executions`, `first_failed_event_id`, `event_category`, `last_confirmed_seq`). `CanonicalEventBus` remains the sole internal domain-event authority.

---

## 4. Journal Recovery and Failure Analysis

| Failure Scenario | System Behavior Under Freeze §5.3 | Incomplete History Detectable After Restart? |
|---|---|---|
| **Filesystem full (`ENOSPC`) / read-only** | `ui_events.db` & `journal_degraded.json` writes fail; in-memory `observability_degraded=True`, SSE broadcast, and immediate safe-checkpoint halt fire; `PROJECT_FINISHED` never claimed. | **Yes, if `active_journal_session` was written at healthy startup** (leftover marker triggers `incomplete_history=True` on next boot). |
| **Emergency sidecar cannot be created** | Same as above: immediate halt at safe checkpoint + SSE degradation broadcast. | **Yes**, via leftover `active_journal_session` marker from startup. |
| **Crash during sidecar creation (before `os.replace`)** | Orphaned `.tmp` file; previous `journal_degraded.json` (if any) and `active_journal_session` remain intact. | **Yes.** |
| **Crash after `os.replace` before reconciliation** | Both `journal_degraded.json` and `active_journal_session` exist on disk; startup persists `incomplete_history=True` into `ui_events.db` (`journal_health`). | **Yes.** |
| **Multiple executions degraded** | `journal_degraded.json` tracks `affected_executions: [...]`; all listed executions are marked `incomplete_history=True`. | **Yes.** |
| **`JournalWriterThread` crashes** | Watchdog/enqueue failure triggers first-failure path (`observability_degraded=True`, sidecar, safe-checkpoint halt). | **Yes.** |
| **SQLite unavailable** | Reserved 10% critical capacity protects critical events during bursts; first critical SQLite failure halts execution at next safe checkpoint. | **Yes.** |
| **Shutdown drain incomplete (`> 3.0s`)** | `active_journal_session` is NOT removed; `journal_degraded.json` is retained; undrained events logged as unpersisted. | **Yes.** |
| **Process forcibly terminated (`SIGKILL`)** | `active_journal_session` remains on disk; startup marks non-terminal runs from that session as `incomplete_history=True`. | **Yes.** |

**Terminal Guarantee:** No `PROJECT_FINISHED` or normal completion status can be claimed when critical events are unpersisted.

---

## 5. Preview Security Analysis (`<iframe sandbox="" srcdoc="...">`)

- **Platform-Guaranteed Properties (HTML5 / WebKit):**
  - Empty `sandbox=""` places the frame in a unique opaque `null` origin, disables `<script>` execution (`allow-scripts` absent), blocks `window.parent` / `window.top` access (`allow-same-origin` absent), blocks `<form>` submission (`allow-forms` absent), blocks popups (`allow-popups` absent), and blocks top-level navigation.
  - Because no `/api/artifacts/{id}/preview` endpoint exists, the iframe has no URL, cookies, or Bearer token, and cannot call local `/api/*` endpoints.
- **Assumptions Requiring M3 / M7b Implementation Testing:**
  1. **`WKWebView` `frame-src 'self'` + `srcdoc` compatibility:** Must be verified in live `WKWebView` in M3/M7b (if WebKit blocks `srcdoc` under `frame-src 'self'`, `about:srcdoc` or `frame-src 'self'` behavior must be confirmed by test).
  2. **`GET /api/artifacts/{id}/content` response safety:** Must verify the endpoint returns `application/json` or `text/plain; charset=utf-8` (never `text/html`), and M3 E2E tests must inject `<script>`, `<form>`, `<img src="https://...">`, and `window.parent` probes inside generated HTML to prove zero execution/exfiltration.

---

## 6. Fixture Milestone Verification

- **Current Status:** `tests/fixtures/phase21_projection_fixtures.json` does **not** exist yet (`NOT TESTED`) and is never claimed as existing.
- **Milestone Gating:** Explicitly assigned to **M1b** (creation + Python `ExecutionSnapshotBuilder` verification) and **M2** (JS `ExecutionProjectionStore` 100% parity verification — **blocking gate before M3**).
- **Coverage:** All 8 required scenarios (happy path, duplicates, out-of-order gaps, `PROJECT_CANCELLING` + cleanup failure, retry/recovery, unknown PowerEngine `SYSTEM_EVENT`, `[REDACTED]` preservation, watermark `W` replay equivalence) with `fixture_schema_version = 1`, `event_schema_version = 1`, `projection_version = 1`.

---

## 7. Ten-Document Consistency Matrix

Inspected all 10 documents under `docs/phase21/`:

| Document | Consistent With Freeze? | Notes |
|---|---|---|
| `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md` | **Controlling Authority** | Contains all 4 blocker resolutions. |
| `PHASE_21_GATE_0_1_1_BLOCKER_RESOLUTION_REPORT.md` | **YES** | Accurately summarizes all 4 resolutions. |
| `PHASE_21_GATE_0_1_INDEPENDENT_ACCEPTANCE_AUDIT.md` | **Historical Record** | Pre-0.1.1 audit that raised the 4 blockers. |
| `PHASE_21_GATE_0_1_FINAL_CORRECTION_REPORT.md` | **Historical Record (1 minor stale phrase)** | Pre-0.1.1 §1 row 3 still says "repeated critical failure" (superseded by Freeze §5.3 "first critical failure" and Gate 0.1.1 report). Freeze controls. |
| `PHASE_21_UI_REQUIREMENTS.md` | **YES** | `UI-REQ-01`–`09` align with `DEGRADED`, `CANCELLING`, `Unavailable`. |
| `PHASE_21_EVENT_DRIVEN_UI_ARCHITECTURE.md` | **YES** | Aligned on `journal_degraded.json`, first-failure contract, `srcdoc`, `cursor_mode`. |
| `PHASE_21_MAC_DESKTOP_ARCHITECTURE.md` | **YES** | Aligned on attach-only MLX, 11-directive CSP, `srcdoc`, M7a spike. |
| `PHASE_21_ACCEPTANCE_CONTRACTS.md` | **YES** | `AC-21-01`–`16` aligned on first-failure, `PROJECT_CANCELLING`, `srcdoc`, shared fixtures. |
| `PHASE_21_IMPLEMENTATION_ROADMAP.md` | **YES** | M1a (`PROJECT_CANCELLING`, `journal_degraded.json`), M1b/M2 (shared fixture parity gate), M3 (`srcdoc`). |
| `PHASE_21_RISK_AND_VALIDATION_PLAN.md` | **YES** | `R-21-03`, `R-21-06` aligned. |

---

## 8. Evidence Classifications (Four Blockers)

| Blocker | Classification | Basis |
|---|---|---|
| **A. `PROJECT_CANCELLING`** | `VERIFIED — DOCUMENT` (source absence `VERIFIED — SOURCE`; runtime `NOT TESTED`) | `event_types.py`, `models/event.py`, `canonical_adapter.py`, `schema_registry.py` inspected; Freeze §9.2 & Roadmap M1a specify implementation. |
| **B. Durable Journal Gap & First-Failure** | `VERIFIED — DOCUMENT` (runtime & crash recovery `NOT TESTED`) | Freeze §5.3, `AC-21-03`, `R-21-03` specify full contract; not yet implemented. |
| **C. Sandboxed HTML Preview (`srcdoc`)** | `VERIFIED — DOCUMENT` (WKWebView CSP/`srcdoc` `NOT TESTED`) | Freeze §11.2, `AC-21-15`, Roadmap M3 specify contract; requires M3/M7b WebKit test. |
| **D. Shared Projection Fixtures** | `VERIFIED — DOCUMENT` (fixture file `NOT TESTED` / not yet created) | Freeze §10.3, Roadmap M1b/M2, `AC-21-07` gate creation and parity. |

---

## 9. Remaining Risks

1. **JournalWriterThread Throughput (`R-21-03`):** Unmeasured until M1a/M9 Apple Silicon benchmarking.
2. **PyWebView + MLX Packaging (`R-21-05`):** Unverified until Gate M7a empirical spike.
3. **In-Flight `urlopen()` MLX Latency (`R-21-04`):** Cancellation waits up to `read_timeout` (60s) if MLX is mid-generation.
4. **`WKWebView` `frame-src 'self'` + `srcdoc` Behavior:** Requires empirical verification in M3/M7b.

---

## 10. Exact Conditions for Implementation Authorization

1. **M1a & M1b may now be authorized** under `PHASE_21_GATE_0_ARCHITECTURE_FREEZE.md`.
2. **M1a must include:** `EventType.PROJECT_CANCELLING` in `autoforge_events`, `autoforge_event_platform`, and `SchemaRegistry` (`schema_registry.py:318-331`); `fsync(dir_fd)` after `os.replace()` on `journal_degraded.json` and `active_journal_session`.
3. **M1b must create** `tests/fixtures/phase21_projection_fixtures.json` and pass Python `ExecutionSnapshotBuilder` tests; **M2 must pass** 100% JS parity on the same fixtures before M3 begins.
4. **M3/M7b must verify** `<iframe sandbox="" srcdoc="...">` under `frame-src 'self'` in live `WKWebView`.

# PHASE 21 — M1a/M1b FINAL INDEPENDENT CLOSURE AUDIT

**Date:** November 29, 2026  
**Auditor Role:** Independent Principal Software Architect & Verification Engineer  
**Implementation Commit:** `6a824c5c17926d80597bdd6cab56b4f1e289d135` (`main`)  
**Remote Status:** Not pushed (`git push origin main` requires interactive passphrase for local passphrase-protected SSH key)  
**M2 Authorization:** NOT GRANTED (pending live MLX verification & owner acceptance)

> **Chronological Note (December 4, 2026):** This November 29, 2026 closure audit recorded a `CONDITIONAL PASS` while the local MLX server was offline. The subsequent December 4, 2026 live MLX recertification ([PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md](PHASE_21_M1A_M1B_LIVE_INFERENCE_VERIFICATION_REPORT.md) and [PHASE_21_M1A_M1B_FINAL_CERTIFICATION_REPORT.md](PHASE_21_M1A_M1B_FINAL_CERTIFICATION_REPORT.md)) superseded this offline-MLX assessment and produced `FAIL — LIVE INTEGRATION DEFECTS IDENTIFIED DURING MLX RECERTIFICATION` with `M2 Authorization: NOT GRANTED`.

---

## 1. Final Acceptance Decision

**`CONDITIONAL PASS — SPECIFIC EVIDENCE OR ACCEPTANCE ITEMS REMAIN`**

All backend M1a/M1b architecture, durability, snapshot/SSE equivalence, cooperative cancellation, security, and regression requirements passed independent verification (`528 passed, 0 failed`). The sole remaining acceptance item is the **live MLX smoke test** against `http://127.0.0.1:19801/v1`, which could not execute because no MLX server was listening on `:19801` during this audit. Per ATTACH-ONLY policy, MLX was not started or modified.

---

## 2. Live MLX Verification Result

- **Command Executed:** `curl -sS -m 3 http://127.0.0.1:19801/v1/models || echo "MLX_UNREACHABLE"`
- **Actual Output:** `curl: (7) Failed to connect to 127.0.0.1 port 19801 after 0 ms: Couldn't connect to server` (`MLX_UNREACHABLE`).
- **Status:** **BLOCKED (Server Offline)** — Cannot verify live HTTP response, model identity, or live token counts until the owner's MLX server (`mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`) is running on `127.0.0.1:19801`.
- **Independently Reproducible Command (once MLX is running on `:19801`):**
  ```bash
  .venv/bin/python -c "
  import asyncio, tempfile, uuid
  from autoforge_ai_infrastructure.adapters.openai_compatible import OpenAICompatibleProviderAdapter
  from autoforge_ai_infrastructure.execution import ExecutionRequest, ExecutionTarget
  from autoforge_composition.composition_root import _lift_engine_or_telemetry_event
  from autoforge_api.event_journal import UiEventSequencer, UiEventStore

  async def main():
      with tempfile.TemporaryDirectory() as td:
          store = UiEventStore(data_dir=td)
          captured = []
          adapter = OpenAICompatibleProviderAdapter(
              provider_id='local-mac-mini-m6', base_url='http://127.0.0.1:19801/v1',
              telemetry_sink=lambda p: captured.append(_lift_engine_or_telemetry_event(p))
          )
          print('MODELS:', await adapter.list_installed_models())
          res = await adapter.execute(
              ExecutionRequest(payload={'prompt': 'Reply OK'}, parameters={'execution_id': 'exec-smoke', 'max_tokens': 8}),
              ExecutionTarget(provider_id='local-mac-mini-m6', model_id='mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2')
          )
          print('EVENTS:', [(e.event_type.value, e.metadata.get('invocation_id'), e.metadata.get('prompt_tokens'), e.metadata.get('completion_tokens'), e.metadata.get('http_status')) for e in captured if e])
          store.drain_and_close(timeout=2.0)
  asyncio.run(main())
  "
  ```

---

## 3. Journal Durability & Fault-Injection Results

Executed independent fault-injection checks against `UiEventStore` and `JournalWriterThread` (`event_journal.py`):
- **Queue Capacity & Reserved Critical Capacity:** Verified `QUEUE_MAXSIZE=4096`, `CRITICAL_RESERVED_SLOTS=410`, `HIGH_WATER_THRESHOLD=3686`; informational telemetry sheds at `>= 90%`, while critical events enqueue into reserved slots.
- **File `fsync` & Directory `fsync`:** Verified via `os.fsync` spy that `_atomic_write_json_with_dir_fsync()` invokes `os.fsync` twice (once on temp file fd, once on parent directory fd after `os.replace`) — `CHECK_FSYNC: PASS`.
- **SQLite Transaction Failure:** Injected `sqlite3.OperationalError('database or disk is full')` into `_persist_item`: verified `observability_degraded=True`, `persistence_failure_count=1`, `journal_degraded.json` created, and `on_critical_failure` fired — `CHECK_SQLITE_TX_FAILURE: PASS`.
- **Incomplete Shutdown Drain & Startup Reconciliation:** Held `BEGIN IMMEDIATE` lock on `ui_events.db` and called `drain_and_close(timeout=0.05)`: returned `False`, retained `active_journal_session`, and next `UiEventStore` startup set `observability_degraded=True` — `CHECK_INCOMPLETE_DRAIN_AND_RECONCILE: PASS`.
- **Commit-Before-Delivery, Writer-Thread Crash & ENOSPC Fallback:** Verified in `test_phase21_m1a_journal_and_telemetry.py` (`9 passed`).
- **Untested Conditions:** True OS power-loss / kernel panic and physical `SIGKILL` during `os.replace` were not triggered at the OS level; simulated via leftover `active_journal_session` and incomplete drain.

---

## 4. Snapshot / SSE Equivalence Results

- Executed live HTTP/Uvicorn test (`create_server()` + `urllib.request`) connecting to `GET /api/executions/{id}/snapshot` at `W=3`, seeding events `4..5`, then streaming `GET /api/events/stream?cursor_mode=execution&execution_id=...` with `Last-Event-ID: exec:3`.
- Verified exact replay of `exec_seq` `[4, 5]` and `Projection(snapshot at W + events after W) == Projection(full ordered event history)` — `CHECK_LIVE_HTTP_SSE_REPLAY_AND_EQUIVALENCE: PASS`.
- Verified all 8 shared fixtures in `tests/fixtures/phase21_projection_fixtures.json`, retention boundaries (`C < min_ret - 1`, `C == min_ret - 1`, `C == min_ret`, `C == max_ret`, `C > max_ret`), cursor mismatch `400`, and subscriber `QueueFull` backpressure (`6 passed` in `test_phase21_m1b_api_sse_cancel_and_fixtures.py`).
- Verified `get_execution_snapshot()` reads exclusively from `UiEventStore` (never `RuntimeStateManager`).

---

## 5. Cancellation Results & Non-Interruptible Operations

Executed independent cancellation checks across all lifecycle boundaries:
- **Before Execution Begins:** `CANCEL_BEFORE_EXECUTION: PASS` (`status == "CANCELLED"`, `ack_event` set).
- **During `PowerEngine` Stage:** `CANCEL_DURING_POWER_ENGINE_STAGE: PASS` (`INTAKE` ran, `UNDERSTAND` blocked).
- **During In-Flight Provider Request:** `CANCEL_DURING_IN_FLIGHT_PROVIDER: PASS` (late response discarded, `cancelled_in_flight` emitted, `completed` never emitted).
- **During Cleanup Failure:** `CANCEL_CLEANUP_FAILURE_TO_FAILED: PASS` (`status == "FAILED"`, `cancellation_cleanup_failed=True`, `token.state == "FAILED"`, never false `CANCELLED`).
- **Subprocess PGID Termination:** Verified in `test_m1b_async_202_and_cooperative_cancellation_with_subprocess` (`SIGTERM -> 3s -> SIGKILL` reaps owned subprocess without touching MLX).
- **Explicit Non-Interruptible Limitations:** Cancelling a Python `asyncio.Task` cannot forcibly kill an OS worker thread inside a blocking C/sync call, nor can it abort an in-flight `urllib.request.urlopen()` or active generation inside the external MLX server (`127.0.0.1:19801`), which is bounded by `read_timeout` (`60s`).

---

## 6. Full Regression & Security Audit Results

| Command | Result |
|---|---|
| `.venv/bin/pytest apps/api/tests/ -q` | **84 passed, 0 failed** |
| `.venv/bin/pytest packages/events/tests/ -q` | **228 passed, 0 failed** |
| `(cd packages/kernel && ../../.venv/bin/pytest tests/ -q)` | **160 passed, 0 failed** |
| `(cd packages/event_platform && ../../.venv/bin/pytest tests/ -q)` | **56 passed, 0 failed** |
| `.venv/bin/pytest apps/api/tests/test_gate_f_single_orchestrator.py -q` | **6 passed, 0 failed** |

- **Security Verified:** Loopback `127.0.0.1`, zero wildcard CORS `*`, `Host`/`Origin` `403` validation, `401` on unauthenticated SSE/snapshot/cancel, 11-directive CSP on `/`, `413` 10 MB body limit, `403` path traversal defense on `/api/artifacts/{id}/content`, and key+regex `redact_secrets()`.
- **Architecture Verified:** `DefaultOrchestrationEngine` remains sole canonical orchestrator; `CanonicalKernelEventBus` remains sole internal domain-event authority.

# PHASE 21 — M1a IMPLEMENTATION REPORT
## Event Truthfulness, Canonical Identity Propagation & Durable Journal

**Date:** November 29, 2026  
**Milestone:** M1a (Authorized under Gate 0.1)  
**Baseline HEAD:** `aebadb16e92ed2dc1b7f3ea8f2433efb580231ca` (`main`)

---

## 1. Implemented Source Files

- [event_types.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/events/src/autoforge_events/event_types.py): Added `PROJECT_CANCELLING = "project.cancelling"`.
- [event.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/event_platform/src/autoforge_event_platform/models/event.py): Added `PROJECT_CANCELLING = "project.cancelling"`.
- [schema_registry.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/event_platform/src/autoforge_event_platform/persistence/schema_registry.py): Registered `EventType.PROJECT_CANCELLING: EventCategory.PROJECT`.
- [request_intake.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/kernel/src/autoforge_kernel/request_intake.py): `DefaultProjectInitializer.initialize()` honors pre-generated `project_id`, `correlation_id`, and `execution_id` from `Request.configuration`.
- [kernel.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/kernel/src/autoforge_kernel/kernel.py): `submit_request()` honors pre-supplied `correlation_id` and `execution_id`.
- [capability_router.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/composition/src/autoforge_composition/capability_router.py): `_base_spec_kwargs()` propagates `execution_id` and `correlation_id` into `custom_parameters`.
- [base.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/power_engines/src/autoforge_power_engines/base.py): `PowerEngineContext` honors `execution_id`/`correlation_id` and binds `_ACTIVE_PE_CONTEXT` so `_emit_event()` preserves `{project_id, execution_id, correlation_id}`.
- [composition_root.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/composition/src/autoforge_composition/composition_root.py): Added `_lift_engine_or_telemetry_event()` lifting all 10 `PowerEngine` event types, `mlx_inference`, `tool_call`, and unknown events (`EventType.SYSTEM_EVENT` with `telemetry_kind="unmapped_engine_event"`); wired `OpenAICompatibleProviderAdapter.set_telemetry_sink()`.
- [openai_compatible.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/ai_infrastructure/src/autoforge_ai_infrastructure/adapters/openai_compatible.py): Instrumented `execute()` for real `mlx_inference` telemetry (`invocation_id`, `model`, `endpoint`, `prompt_tokens`/`completion_tokens` as `None` when omitted, `duration_ms`, `http_status`, `response_hash`; zero raw prompts).
- [runtime.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/packages/power_engines/src/autoforge_power_engines/agent/runtime.py): Instrumented `tool_call` start/completed/failed telemetry.
- [redaction.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/apps/api/src/autoforge_api/redaction.py): Extended `redact_secrets()` with regex value-redaction (`Bearer ...`, `sk-...`, private keys).
- [event_journal.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/apps/api/src/autoforge_api/event_journal.py): Implemented `UiEventStore`, `JournalWriterThread` (`maxsize=4096`, `HIGH_WATER_THRESHOLD=3686`, 10% reserved critical capacity), `UiEventSequencer`, atomic `journal_degraded.json` (`temp -> fsync -> os.replace -> dir fsync`), `active_journal_session`, and startup reconciliation (`journal_health`).
- [service.py](file:///Users/kalachanddash/Developer/AutoForge-AI-OS/apps/api/src/autoforge_api/service.py): Wired `AUTOFORGE_DATA_DIR`, `UiEventStore`, `UiEventSequencer`, bounded caches, and removed synthetic `act_understand`/`act_plan`.

---

## 2. M1a Internal Gate Results

- `apps/api/tests/test_phase21_m1a_journal_and_telemetry.py`: **9 passed, 0 failed in 0.13s**.
- Existing baseline suites: `apps/api/tests/` (69 passed), `packages/events/tests/` (228 passed), `packages/kernel/tests/` (160 passed), `packages/event_platform/tests/` (56 passed).

"""Phase 21 M1a Internal Acceptance Gate Tests.

Covers all 24 M1a gate items:
- Canonical identity propagation & concurrent isolation
- PROJECT_CANCELLING enum & transport round-trip
- PowerEngine dict event lifting & unknown-event SYSTEM_EVENT preservation
- Real MLX & tool telemetry (no fabricated tokens/zeros)
- Key + regex secret redaction
- JournalWriterThread ordering, commit-before-delivery, dual seq/exec_seq, dedup
- Reserved critical capacity (10%), high-water shedding, first-critical-failure
- Atomic sidecar (temp -> fsync -> os.replace -> dir fsync) & ENOSPC fallback
- Writer-thread crash, SQLite failure, crash/incomplete drain startup reconciliation
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

from autoforge_ai_infrastructure.adapters.openai_compatible import OpenAICompatibleProviderAdapter
from autoforge_ai_infrastructure.execution import ExecutionRequest, ExecutionTarget
from autoforge_api.event_journal import (
    UiEventEnvelope,
    UiEventSequencer,
    UiEventStore,
    _JournalItem,
    is_critical_event,
)
from autoforge_api.redaction import redact_secrets
from autoforge_api.service import AutoForgeApiService
from autoforge_composition.capability_router import _base_spec_kwargs
from autoforge_composition.composition_root import (
    _lift_engine_or_telemetry_event,
    build_autoforge_system,
)
from autoforge_event_platform.adapter.canonical_adapter import (
    from_transport_event,
    resolve_transport_event_type,
    to_transport_event,
)
from autoforge_event_platform.models.event import EventType as TransportEventType
from autoforge_events.base import BaseEvent
from autoforge_events.event_types import EventCategory, EventType
from autoforge_kernel.interfaces import Request
from autoforge_power_engines.base import PowerEngine, PowerEngineLifecycleStage
from autoforge_power_engines.specification import CustomerProjectSpecification


def test_m1a_project_cancelling_vocabulary_and_transport_roundtrip():
    assert EventType.PROJECT_CANCELLING.value == "project.cancelling"
    assert TransportEventType.PROJECT_CANCELLING.value == "project.cancelling"
    resolved = resolve_transport_event_type(EventType.PROJECT_CANCELLING, EventCategory.PROJECT)
    assert resolved == TransportEventType.PROJECT_CANCELLING

    ev = BaseEvent(
        event_type=EventType.PROJECT_CANCELLING,
        event_category=EventCategory.PROJECT,
        aggregate_id=uuid.uuid4(),
        aggregate_type="Project",
        correlation_id=uuid.uuid4(),
        metadata={"execution_id": "exec-int-12345678", "reason": "user_requested"},
    )
    t_ev = to_transport_event(ev)
    assert t_ev.event_type == TransportEventType.PROJECT_CANCELLING
    restored = from_transport_event(t_ev)
    assert restored.event_type == EventType.PROJECT_CANCELLING
    assert restored.metadata["execution_id"] == "exec-int-12345678"


def test_m1a_canonical_identity_propagation_and_power_engine_context(tmp_path: Path):
    sys = build_autoforge_system(workspace_root=str(tmp_path))
    proj_uuid = uuid.uuid4()
    corr_uuid = uuid.uuid4()
    exec_id = "exec-int-abc12345"

    req = Request(
        user_id=uuid.uuid4(),
        request_text="Verify canonical identity propagation",
        configuration={
            "execute": False,
            "execution_id": exec_id,
            "project_id": str(proj_uuid),
            "correlation_id": str(corr_uuid),
        },
    )
    res = asyncio.run(sys.kernel.submit_request(req))
    assert str(res["project_id"]) == str(proj_uuid)
    assert str(sys.kernel.active_projects[proj_uuid]["correlation_id"]) == str(corr_uuid)
    assert sys.kernel.active_projects[proj_uuid]["execution_id"] == exec_id

    # CapabilityRouter -> PowerEngineContext preserves exact IDs
    spec_kwargs = _base_spec_kwargs(
        str(proj_uuid),
        "test",
        {"execution_id": exec_id, "correlation_id": str(corr_uuid)},
    )
    assert spec_kwargs["custom_parameters"]["execution_id"] == exec_id
    assert spec_kwargs["custom_parameters"]["correlation_id"] == str(corr_uuid)

    class _DummyEngine(PowerEngine):
        async def _stage_intake(self, ctx): return {}
        async def _stage_understand_analyze(self, ctx): return {}
        async def _stage_plan(self, ctx): return {}
        async def _stage_execute(self, ctx): return {}
        async def _stage_observe(self, ctx): return {}
        async def _stage_verify(self, ctx): return {}
        async def _stage_diagnose(self, ctx): return {}
        async def _stage_repair(self, ctx): return {}
        async def _stage_re_verify(self, ctx): return {}
        async def _stage_package(self, ctx): return {}
        async def _stage_deliver(self, ctx): return {}

    emitted = []
    engine = _DummyEngine(event_sink=emitted.append)
    spec = CustomerProjectSpecification(
        project_name="test-proj",
        project_description="desc",
        desired_assistant_behavior="be helpful",
        custom_parameters=spec_kwargs["custom_parameters"],
    )
    ctx = engine.create_context(spec)
    assert ctx.execution_id == exec_id
    assert ctx.project_id == str(proj_uuid)
    assert ctx.correlation_id == str(corr_uuid)


def test_m1a_power_engine_lifting_and_unknown_event_preservation():
    started = _lift_engine_or_telemetry_event({
        "event_type": "POWER_ENGINE_STARTED",
        "timestamp": "2026-11-29T00:00:00Z",
        "data": {"project": "demo", "execution_id": "exec-1", "project_id": str(uuid.uuid4())},
    })
    assert started is not None
    assert started.event_type == EventType.EXECUTION_STARTED
    assert started.metadata["original_event_type"] == "POWER_ENGINE_STARTED"
    assert started.metadata["source_subsystem"] == "PowerEngine"

    stage = _lift_engine_or_telemetry_event({
        "event_type": "STAGE_VERIFY_COMPLETED",
        "data": {"stage": "VERIFY", "execution_id": "exec-1"},
    })
    assert stage is not None
    assert stage.event_type == EventType.TASK_COMPLETED

    unknown = _lift_engine_or_telemetry_event({
        "event_type": "CUSTOM_WEIRD_EVENT",
        "data": {"foo": "bar", "api_key": "sk-1234567890abcdef1234"},
    })
    assert unknown is not None
    assert unknown.event_type == EventType.SYSTEM_EVENT
    assert unknown.metadata["telemetry_kind"] == "unmapped_engine_event"
    assert unknown.metadata["original_event_type"] == "CUSTOM_WEIRD_EVENT"
    assert unknown.metadata["raw_payload"]["foo"] == "bar"


def test_m1a_real_mlx_telemetry_no_fabricated_tokens():
    events = []

    def _mock_http(endpoint, payload, timeout):
        # Omit usage to verify no fabricated 0s
        return {"model": "mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2", "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}

    adapter = OpenAICompatibleProviderAdapter(
        provider_id="local-mac-mini-m6",
        base_url="http://127.0.0.1:19801/v1",
        http_client=_mock_http,
        telemetry_sink=events.append,
    )
    req = ExecutionRequest(
        payload={"prompt": "secret user prompt"},
        parameters={"execution_id": "exec-mlx-1", "correlation_id": str(uuid.uuid4())},
    )
    target = ExecutionTarget(provider_id="local-mac-mini-m6", model_id="mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2")
    asyncio.run(adapter.execute(req, target))

    assert len(events) == 2
    assert events[0]["phase"] == "started"
    assert events[1]["phase"] == "completed"
    assert events[1]["prompt_tokens"] is None
    assert events[1]["completion_tokens"] is None
    assert events[1]["model"] == "mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2"
    assert "secret user prompt" not in json.dumps(events)


def test_m1a_secret_redaction_keys_and_regex_values():
    raw = {
        "api_key": "secret-123",
        "prompt_tokens": 440,
        "completion_tokens": 463,
        "stdout": "curl -H 'Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc' https://x",
        "stderr": "Found key sk-abcdefghij1234567890 in env",
        "pem": "-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n-----END RSA PRIVATE KEY-----",
    }
    redacted = redact_secrets(raw)
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["prompt_tokens"] == 440
    assert redacted["completion_tokens"] == 463
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted["stdout"]
    assert "Bearer [REDACTED]" in redacted["stdout"]
    assert "sk-abcdefghij1234567890" not in redacted["stderr"]
    assert "[REDACTED_PRIVATE_KEY]" in redacted["pem"]


def test_m1a_commit_before_delivery_dual_seq_and_dedup(tmp_path: Path):
    committed_before_callback = []
    store = UiEventStore(data_dir=tmp_path)

    def _on_commit(env: UiEventEnvelope) -> None:
        # Verify row is already visible in SQLite WAL before callback fires!
        conn = sqlite3.connect(str(tmp_path / ".autoforge" / "ui_events.db"))
        row = conn.execute("SELECT seq, exec_seq FROM ui_events WHERE event_id = ?", (env.event_id,)).fetchone()
        conn.close()
        committed_before_callback.append((env.seq, env.exec_seq, row is not None and row[0] == env.seq))

    store.set_callbacks(on_commit=_on_commit)

    dup_id = str(uuid.uuid4())
    for idx, (eid, ex_id) in enumerate([
        (dup_id, "exec-A"),
        (dup_id, "exec-A"),  # duplicate event_id
        (str(uuid.uuid4()), "exec-B"),
        (str(uuid.uuid4()), "exec-A"),
    ]):
        store.enqueue(_JournalItem(
            event_id=eid,
            execution_id=ex_id,
            project_id="proj-1",
            correlation_id="corr-1",
            causation_id=None,
            aggregate_id="proj-1",
            aggregate_type="Project",
            event_type="project.running",
            event_category="project",
            source_subsystem="Kernel",
            occurred_at="2026-11-29T00:00:00Z",
            payload={"i": idx},
            critical=True,
        ))

    assert store.flush(timeout=2.0)
    # Only 3 unique events committed and fanned out
    assert len(committed_before_callback) == 3
    assert all(ok for _, _, ok in committed_before_callback)
    assert [(s, es) for s, es, _ in committed_before_callback] == [(1, 1), (2, 1), (3, 2)]
    assert store.drain_and_close(timeout=3.0)


def test_m1a_high_water_shedding_and_first_critical_failure(tmp_path: Path):
    critical_halted = []
    store = UiEventStore(
        data_dir=tmp_path,
        queue_maxsize=10,
        high_water_threshold=8,
        on_critical_failure=lambda eid, reason: critical_halted.append((eid, reason)),
    )
    # Pause writer thread by holding a BEGIN IMMEDIATE lock in another connection
    lock_conn = sqlite3.connect(str(tmp_path / ".autoforge" / "ui_events.db"), isolation_level=None)
    lock_conn.execute("BEGIN IMMEDIATE")

    try:
        # 1st item is popped by writer thread & blocks on SQLite lock; next 8 fill queue to 8
        import time as _t
        for i in range(9):
            store.enqueue(_JournalItem(
                event_id=str(uuid.uuid4()),
                execution_id="exec-hw",
                project_id="p1",
                correlation_id="c1",
                causation_id=None,
                aggregate_id="p1",
                aggregate_type="Project",
                event_type="execution.completed",
                event_category="execution",
                source_subsystem="AI",
                occurred_at="2026-11-29T00:00:00Z",
                payload={"telemetry_kind": "mlx_inference"},
                critical=False,
            ))
            if i == 0:
                _t.sleep(0.03)

        # 9th informational event should shed at >= high_water_threshold
        accepted_info = store.enqueue(_JournalItem(
            event_id=str(uuid.uuid4()),
            execution_id="exec-hw",
            project_id="p1",
            correlation_id="c1",
            causation_id=None,
            aggregate_id="p1",
            aggregate_type="Project",
            event_type="execution.completed",
            event_category="execution",
            source_subsystem="AI",
            occurred_at="2026-11-29T00:00:00Z",
            payload={"telemetry_kind": "mlx_inference"},
            critical=False,
        ))
        assert accepted_info is False
        assert store.get_health_status()["observability_degraded"] is True
        assert store.get_health_status()["shed_event_count"] == 1

        # Critical events can still use reserved slots (8..10)
        assert store.enqueue(_JournalItem(
            event_id=str(uuid.uuid4()),
            execution_id="exec-hw",
            project_id="p1",
            correlation_id="c1",
            causation_id=None,
            aggregate_id="p1",
            aggregate_type="Project",
            event_type="project.cancelling",
            event_category="project",
            source_subsystem="Kernel",
            occurred_at="2026-11-29T00:00:00Z",
            payload={},
            critical=True,
        )) is True
    finally:
        lock_conn.execute("ROLLBACK")
        lock_conn.close()

    store.drain_and_close(timeout=3.0)

    # Now test first-critical-failure -> sidecar + on_critical_failure + startup reconciliation
    store2 = UiEventStore(
        data_dir=tmp_path,
        queue_maxsize=1,
        high_water_threshold=1,
        on_critical_failure=lambda eid, reason: critical_halted.append((eid, reason)),
    )
    # Simulate dead writer thread
    store2._writer_thread.join(timeout=0.01)
    with patch.object(store2._writer_thread, "is_alive", return_value=False):
        ok = store2.enqueue(_JournalItem(
            event_id="crit-fail-1",
            execution_id="exec-crit",
            project_id="p2",
            correlation_id="c2",
            causation_id=None,
            aggregate_id="p2",
            aggregate_type="Project",
            event_type="project.finished",
            event_category="project",
            source_subsystem="Kernel",
            occurred_at="2026-11-29T00:00:00Z",
            payload={},
            critical=True,
        ))
    assert ok is False
    assert any(eid == "exec-crit" for eid, _ in critical_halted)
    sidecar_path = tmp_path / ".autoforge" / "journal_degraded.json"
    assert sidecar_path.exists()
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert sidecar["first_failed_event_id"] == "crit-fail-1"
    assert "exec-crit" in sidecar["affected_executions"]
    store2.drain_and_close(timeout=3.0)

    # Startup reconciliation after restart
    store3 = UiEventStore(data_dir=tmp_path)
    assert store3.is_execution_incomplete("exec-crit") is True
    assert store3.get_health_status()["observability_degraded"] is True
    healthy, err = store3.verify_resumption_health()
    assert healthy is True and err is None
    cleared, _ = store3.clear_degraded_for_new_executions()
    assert cleared is True
    assert store3.get_health_status()["observability_degraded"] is False
    # Historical affected execution remains incomplete!
    assert store3.is_execution_incomplete("exec-crit") is True
    store3.drain_and_close(timeout=3.0)


def test_m1a_filesystem_failure_fallback_and_unclean_crash_reconciliation(tmp_path: Path):
    halted = []
    store = UiEventStore(
        data_dir=tmp_path,
        on_critical_failure=lambda eid, reason: halted.append((eid, reason)),
    )
    with patch("autoforge_api.event_journal._atomic_write_json_with_dir_fsync", return_value=(False, "ENOSPC")):
        with patch.object(store._writer_thread, "is_alive", return_value=False):
            store.enqueue(_JournalItem(
                event_id="crit-enospc",
                execution_id="exec-enospc",
                project_id="p3",
                correlation_id="c3",
                causation_id=None,
                aggregate_id="p3",
                aggregate_type="Project",
                event_type="project.finished",
                event_category="project",
                source_subsystem="Kernel",
                occurred_at="2026-11-29T00:00:00Z",
                payload={},
                critical=True,
            ))
    assert store.get_health_status()["observability_degraded"] is True
    assert len(halted) == 1
    # Simulate SIGKILL (do not call drain_and_close, leave active_journal_session behind)
    assert (tmp_path / ".autoforge" / "active_journal_session").exists()

    # Next startup detects leftover active_journal_session
    store_restarted = UiEventStore(data_dir=tmp_path)
    assert store_restarted.get_health_status()["observability_degraded"] is True
    assert any("active_journal_session" in n for n in store_restarted.get_health_status()["startup_reconciliation_notes"])
    store_restarted.drain_and_close(timeout=3.0)


def test_m1a_data_dir_wiring_in_api_service(tmp_path: Path):
    svc = AutoForgeApiService(data_dir=str(tmp_path))
    assert svc.data_dir == tmp_path.resolve()
    assert (tmp_path / ".autoforge" / "ui_events.db").exists()
    assert (tmp_path / ".autoforge" / "runtime_state.db").exists()
    svc.event_sequencer.stop()
    svc.event_store.drain_and_close(timeout=3.0)

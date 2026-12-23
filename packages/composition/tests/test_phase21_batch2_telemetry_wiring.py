"""Phase 21 Batch 2 tests: telemetry sink attachment via public ExecutorRegistry and RAG engine."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from autoforge_composition.composition_root import build_autoforge_system
from autoforge_events.event_types import EventType
from autoforge_power_engines.base import PowerEngineContext
from autoforge_power_engines.rag.engine import RAGKnowledgePowerEngine
from autoforge_power_engines.specification import CustomerProjectSpecification


def test_composition_attaches_telemetry_sink_via_public_registry_and_propagates_to_bus(
    tmp_path: Path,
) -> None:
    system = build_autoforge_system(
        workspace_root=str(tmp_path / "ws"),
    )
    registry = system.execution_engine._ai._executor
    assert not hasattr(registry, "_adapters")

    bound_ids = registry.bound_providers()
    assert bound_ids, "Expected at least one bound provider in ExecutorRegistry"

    attached_sinks = []
    for pid in bound_ids:
        adapter = registry.get(pid)
        assert adapter is not None
        sink = getattr(adapter, "_telemetry_sink", None)
        assert callable(sink), f"Provider {pid} missing _telemetry_sink after composition"
        attached_sinks.append((pid, adapter, sink))

    # Subscribe to CanonicalEventBus and verify a telemetry event emitted via the
    # attached sink actually arrives on the canonical bus.
    received: list[Any] = []
    system.events.subscribe(
        lambda ev: received.append(ev),
        event_types=[EventType.EXECUTION_COMPLETED],
    )

    pid, _adapter, sink = attached_sinks[0]
    sink(
        {
            "telemetry_kind": "mlx_inference",
            "phase": "completed",
            "provider_id": pid,
            "execution_id": "exec-batch2-001",
            "project_id": "00000000-0000-0000-0000-000000000002",
            "correlation_id": "00000000-0000-0000-0000-000000000001",
            "model": "mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2",
            "outcome": "succeeded",
        }
    )

    assert len(received) == 1
    ev = received[0]
    assert ev.metadata.get("execution_id") == "exec-batch2-001"
    assert ev.metadata.get("provider_id") == pid


def test_rag_engine_attaches_telemetry_sink_and_propagates_metadata(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    emitted: list[dict[str, Any]] = []
    engine = RAGKnowledgePowerEngine(
        event_sink=lambda payload: emitted.append(dict(payload)),
    )

    captured: dict[str, Any] = {}

    class _FakeLocalAdapter:
        def __init__(self, **_kwargs: Any) -> None:
            self._telemetry_sink = None

        def set_telemetry_sink(self, sink: Any) -> None:
            self._telemetry_sink = sink

        async def check_health(self, timeout: float = 5.0) -> bool:
            captured["health_timeout"] = timeout
            return True

        async def execute(self, request: Any, target: Any = None) -> dict[str, Any]:
            captured["request_parameters"] = dict(request.parameters)
            if self._telemetry_sink is not None:
                self._telemetry_sink(
                    {
                        "event_type": "telemetry.provider_invoked",
                        "execution_id": request.parameters.get("execution_id"),
                        "project_id": request.parameters.get("project_id"),
                        "correlation_id": request.parameters.get("correlation_id"),
                    }
                )
            return {
                "content": "Grounded answer",
                "input_tokens": 12,
                "output_tokens": 4,
            }

    class _FakeRepairEngine:
        def __init__(self, _delivery_dir: Any) -> None:
            pass

        def run_customer_tests(self) -> dict[str, Any]:
            return {"passed": True, "tests_run": 1}

    monkeypatch.setattr(
        "autoforge_ai_infrastructure.adapters.LocalRuntimeProviderAdapter",
        _FakeLocalAdapter,
    )
    monkeypatch.setattr(
        "autoforge_power_engines.rag.engine.RAGClosedLoopRepairEngine",
        _FakeRepairEngine,
    )

    delivery_dir = tmp_path / "rag_delivery"
    delivery_dir.mkdir(parents=True, exist_ok=True)
    ctx = PowerEngineContext(
        execution_id="exec-rag-1",
        project_id="proj-rag-1",
        correlation_id="corr-rag-1",
        specification=CustomerProjectSpecification(
            project_name="RAG Test",
            project_description="Verify RAG telemetry",
        ),
        output_root=tmp_path,
        delivery_dir=delivery_dir,
    )
    chunk = SimpleNamespace(
        content="AutoForge is an autonomous software engineering OS.",
        model_dump=lambda: {"content": "AutoForge is an autonomous software engineering OS.", "source": "doc.md"},
    )
    engine._in_flight_chunks["exec-rag-1"] = [chunk]

    asyncio.run(engine._stage_verify(ctx))

    assert captured["request_parameters"]["execution_id"] == "exec-rag-1"
    assert captured["request_parameters"]["project_id"] == "proj-rag-1"
    assert captured["request_parameters"]["correlation_id"] == "corr-rag-1"
    assert captured["request_parameters"]["stage"] == "EXECUTE"
    assert len(emitted) == 1
    assert emitted[0]["execution_id"] == "exec-rag-1"

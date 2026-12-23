"""Integration tests for automatic in-flight invalidation lifecycle in WorkforceDispatcher."""
from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest

from autoforge_composition.execution_wiring import build_execution_engine
from autoforge_event_platform import EventPlatform
from autoforge_event_platform.adapter import CanonicalEventBus
from autoforge_events.event_types import EventType
from autoforge_execution import ExecutionGovernance, LoopConfig, WorkspaceEnvironment
from autoforge_execution.ai_adapter import AIInfrastructureAdapter
from autoforge_execution.context import ExecutionContext
from autoforge_execution.dependency_graph import ExecutionDependencyGraph
from autoforge_execution.invalidation import InvalidationCoordinator
from autoforge_execution.models import ArtifactRecord, EvaluationResult
from autoforge_workforce.dispatch import WorkforceDispatcher
from autoforge_workflows.models import TaskDefinition


class _DummyProvider:
    async def generate_implementation(self, context: ExecutionContext) -> list[dict[str, str]]:
        return []

    async def generate_repair(self, context: ExecutionContext, diagnosis: Any) -> list[dict[str, str]]:
        return []

    async def diagnose_failure(self, context: ExecutionContext, evaluation: Any, commands: list[Any]) -> Any:
        return None


def _make_task(task_id: str, worker_type: str, **input_data: Any) -> TaskDefinition:
    return TaskDefinition(
        task_id=task_id,
        name=f"Task {task_id}",
        description="Integration test task",
        task_type=worker_type,
        input_data=input_data,
    )


def test_execution_wiring_injects_invalidation_coordinator(tmp_path: Path) -> None:
    engine = build_execution_engine(workspace_root=str(tmp_path))
    assert isinstance(engine._dispatcher, WorkforceDispatcher)
    assert engine._dispatcher._dependency_graph is engine.dependency_graph
    assert engine._dispatcher._invalidation_coordinator is engine.invalidation_coordinator


@pytest.mark.asyncio
async def test_automatic_in_flight_registration_targeted_invalidation_and_cleanup(tmp_path: Path) -> None:
    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus, schema_registry=platform.schema_registry)
    emitted: list[Any] = []
    bus.subscribe(
        lambda e: emitted.append(e),
        event_types=[EventType.ENTITY_INVALIDATED, EventType.CONTEXT_REFRESHED],
    )

    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph, event_sink=bus)
    env = WorkspaceEnvironment(tmp_path)
    dispatcher = WorkforceDispatcher(
        env,
        _DummyProvider(),
        dependency_graph=graph,
        invalidation_coordinator=coord,
    )

    started_affected = asyncio.Event()
    started_unrelated = asyncio.Event()
    release_workers = asyncio.Event()

    async def fake_execute_task(self, context: ExecutionContext, *, cancellation_lookup: Any = None):
        if context.task_id == "task_affected":
            started_affected.set()
        elif context.task_id == "task_unrelated":
            started_unrelated.set()
        await release_workers.wait()
        return True, [], None

    orig_exec = None
    from autoforge_workforce.workers import WorkforceWorker
    orig_exec = WorkforceWorker.execute_task
    WorkforceWorker.execute_task = fake_execute_task  # type: ignore[method-assign]
    try:
        t_aff = _make_task("task_affected", "backend_engineer", assumptions=["schema_v1"])
        t_unrel = _make_task("task_unrelated", "documentation_engineer", assumptions=["docs_v1"])

        run_aff = asyncio.create_task(dispatcher.dispatch_task(t_aff, workflow_id=uuid.uuid4()))
        run_unrel = asyncio.create_task(dispatcher.dispatch_task(t_unrel, workflow_id=uuid.uuid4()))

        await asyncio.wait_for(asyncio.gather(started_affected.wait(), started_unrelated.wait()), timeout=2.0)

        # A. Both running workers are registered automatically
        handle_aff = coord.get_in_flight_handle("task_affected")
        handle_unrel = coord.get_in_flight_handle("task_unrelated")
        assert handle_aff is not None
        assert handle_unrel is not None

        # B & C. Invalidating schema_v1 reaches task_affected ONLY; task_unrelated stays untouched
        ev, impact = coord.invalidate_entity("assumption:schema_v1", reason="Schema updated to v2")
        assert "task_affected" in impact.affected_tasks
        assert "task_unrelated" not in impact.affected_tasks
        assert len(handle_aff.notices) == 1
        assert "assumption:schema_v1" in handle_aff.stale_entities
        assert "assumption:schema_v1" in handle_aff.context.metadata.get("stale_dependencies", [])
        assert len(handle_unrel.notices) == 0
        assert len(handle_unrel.stale_entities) == 0
        assert "stale_dependencies" not in handle_unrel.context.metadata
        assert any(e.event_type == EventType.CONTEXT_REFRESHED for e in emitted)

        # G. Duplicate event_id and out-of-order stale events are idempotently ignored
        assert coord.handle_invalidation_event(ev) is None
        stale_ev = ev.model_copy(update={"event_id": uuid.uuid4(), "sequence_version": 0})
        assert coord.handle_invalidation_event(stale_ev) is None

        # D. Completed workers are unregistered automatically
        release_workers.set()
        passed_a, _, _, _ = await run_aff
        passed_b, _, _, _ = await run_unrel
        assert passed_a is True and passed_b is True
        assert coord.get_in_flight_handle("task_affected") is None
        assert coord.get_in_flight_handle("task_unrelated") is None
    finally:
        WorkforceWorker.execute_task = orig_exec  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_failed_and_cancelled_workers_are_unregistered(tmp_path: Path) -> None:
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    env = WorkspaceEnvironment(tmp_path)
    dispatcher = WorkforceDispatcher(
        env,
        _DummyProvider(),
        dependency_graph=graph,
        invalidation_coordinator=coord,
    )

    from autoforge_workforce.workers import WorkforceWorker
    orig_exec = WorkforceWorker.execute_task

    # E. Failed worker (exception) is unregistered and exception propagates
    async def failing_exec(self, context: ExecutionContext, *, cancellation_lookup: Any = None):
        assert coord.get_in_flight_handle(context.task_id) is not None
        raise RuntimeError("boom")

    WorkforceWorker.execute_task = failing_exec  # type: ignore[method-assign]
    try:
        with pytest.raises(RuntimeError, match="boom"):
            await dispatcher.dispatch_task(_make_task("task_fail", "backend_engineer"))
        assert coord.get_in_flight_handle("task_fail") is None

        # F. Cancelled worker is unregistered and CancelledError propagates
        started_cancel = asyncio.Event()

        async def cancellable_exec(self, context: ExecutionContext, *, cancellation_lookup: Any = None):
            assert coord.get_in_flight_handle(context.task_id) is not None
            started_cancel.set()
            await asyncio.sleep(10)
            return True, [], None

        WorkforceWorker.execute_task = cancellable_exec  # type: ignore[method-assign]
        t = asyncio.create_task(dispatcher.dispatch_task(_make_task("task_cancel", "qa_engineer")))
        await asyncio.wait_for(started_cancel.wait(), timeout=2.0)
        assert coord.get_in_flight_handle("task_cancel") is not None
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert coord.get_in_flight_handle("task_cancel") is None
    finally:
        WorkforceWorker.execute_task = orig_exec  # type: ignore[method-assign]

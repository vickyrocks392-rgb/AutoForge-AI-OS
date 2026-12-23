"""
Integration tests (A-K) for transitive dependency invalidation and context consistency.
Exercises real WorkforceDispatcher, ExecutionDependencyGraph, InvalidationCoordinator,
and worker execution loops.
"""
from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest

from autoforge_event_platform import EventPlatform
from autoforge_event_platform.adapter import CanonicalEventBus
from autoforge_execution import LoopConfig, WorkspaceEnvironment
from autoforge_execution.context import ExecutionContext
from autoforge_execution.dependency_graph import EntityLifecycleStatus, ExecutionDependencyGraph
from autoforge_execution.invalidation import InvalidationCoordinator
from autoforge_execution.models import DiagnosisReport, WorkerStatus
from autoforge_workforce.dispatch import WorkforceDispatcher
from autoforge_workflows.models import TaskDefinition


def _make_task(task_id: str, worker_type: str = "backend_engineer", **input_data: Any) -> TaskDefinition:
    data = {"verification_commands": [["python3", "-c", "print('ok')"]], **input_data}
    return TaskDefinition(
        task_id=task_id,
        name=f"Task {task_id}",
        description=f"Transitive invalidation test for {task_id}",
        task_type=worker_type,
        input_data=data,
    )


class _TransitiveTestAI:
    """AI provider returning >= 60 chars and exposing upstream_outputs used."""

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}
        self.in_llm_started: dict[str, asyncio.Event] = {}
        self.in_llm_release: dict[str, asyncio.Event] = {}

    async def generate_plan(self, context: ExecutionContext) -> str:
        tid = context.task_id
        self.calls[tid] = self.calls.get(tid, 0) + 1
        if tid in self.in_llm_started:
            self.in_llm_started[tid].set()
        if tid in self.in_llm_release:
            await self.in_llm_release[tid].wait()
        up = (context.input_data or {}).get("upstream_outputs", {})
        return f"Transitive plan for {tid} using upstream_outputs={up} with full verification and dependency checks."

    async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
        up = (context.input_data or {}).get("upstream_outputs", {})
        return [{"path": f"{context.task_id}_out.py", "content": f"UPSTREAM = {up!r}\n"}]

    async def diagnose_failure(self, context: ExecutionContext, failure_evidence: dict[str, Any]) -> DiagnosisReport:
        return DiagnosisReport(root_cause="test")

    async def generate_repair(self, context: ExecutionContext, diagnosis: DiagnosisReport) -> list[dict[str, Any]]:
        return []


def _build_stack(tmp_path: Path, ai: Any) -> tuple[WorkforceDispatcher, ExecutionDependencyGraph, InvalidationCoordinator]:
    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus, schema_registry=platform.schema_registry)
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph, event_sink=bus)
    env = WorkspaceEnvironment(tmp_path)
    dispatcher = WorkforceDispatcher(
        env,
        ai,
        max_concurrent_workers=6,
        loop_config=LoopConfig(max_iterations=2, stop_on_first_pass=True),
        dependency_graph=graph,
        invalidation_coordinator=coord,
    )
    return dispatcher, graph, coord


def _seed_step4_graph(graph: ExecutionDependencyGraph) -> None:
    """Seed: assumption:auth_protocol_v1 -> task:task_04_backend_engineer -> {task_17, task_19}."""
    graph.record_context_dependencies(
        task_id="task_04_backend_engineer",
        assumptions=["auth_protocol_v1"],
    )
    graph.record_context_dependencies(
        task_id="task_17_dependency_impact_analyst",
        assumptions=["migration_wave_1"],
        upstream_outputs={"task_04_backend_engineer": "backend_contract_v1"},
    )
    graph.record_context_dependencies(
        task_id="task_19_migration_engineer",
        assumptions=["migration_wave_1"],
        upstream_outputs={"task_04_backend_engineer": "backend_contract_v1"},
    )
    graph.record_context_dependencies(
        task_id="task_unrelated_log",
        assumptions=["logging_v1"],
    )


@pytest.mark.asyncio
async def test_a_original_scenario_no_replacement_halts_downstream(tmp_path: Path) -> None:
    """A: Invalidating auth_protocol_v1 without replacement prevents downstream continuation."""
    ai = _TransitiveTestAI()
    dispatcher, graph, coord = _build_stack(tmp_path, ai)
    _seed_step4_graph(graph)

    tid = "task_19_migration_engineer"
    ai.in_llm_started[tid] = asyncio.Event()
    ai.in_llm_release[tid] = asyncio.Event()
    tdef = _make_task(
        tid, "migration_engineer",
        assumptions=["migration_wave_1"],
        upstream_outputs={"task_04_backend_engineer": "backend_contract_v1"},
    )

    run_task = asyncio.create_task(dispatcher.dispatch_task(tdef, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started[tid].wait(), timeout=3.0)

    coord.invalidate_entity("assumption:auth_protocol_v1", reason="revoked_no_replacement")
    ai.in_llm_release[tid].set()

    ok, arts, eval_res, worker = await run_task
    assert ok is False
    assert eval_res is not None
    assert any("Cannot safely continue" in f for f in eval_res.failures)
    assert len(arts) == 0
    assert "task_04_backend_engineer" not in tdef.input_data["upstream_outputs"]
    assert graph.get_entity("task:task_04_backend_engineer").status == EntityLifecycleStatus.INVALIDATED
    assert coord.get_in_flight_handle(tid) is None
    assert getattr(worker, "_invalidation_coordinator", None) is None


@pytest.mark.asyncio
async def test_b_c_e_f_replacement_assumption_does_not_validate_stale_backend_contract(tmp_path: Path) -> None:
    """B, C, E, F, H: Replacing auth_protocol_v1 with auth_protocol_v2 invalidates backend_contract_v1;
    downstream migration & dependency_impact_analyst halt safely and unrelated outputs stay intact."""
    ai = _TransitiveTestAI()
    dispatcher, graph, coord = _build_stack(tmp_path, ai)
    _seed_step4_graph(graph)

    for tid, wtype in [
        ("task_17_dependency_impact_analyst", "dependency_impact_analyst"),
        ("task_19_migration_engineer", "migration_engineer"),
        ("task_unaff", "documentation_engineer"),
    ]:
        ai.in_llm_started[tid] = asyncio.Event()
        ai.in_llm_release[tid] = asyncio.Event()

    t17 = _make_task(
        "task_17_dependency_impact_analyst", "dependency_impact_analyst",
        assumptions=["migration_wave_1"],
        upstream_outputs={
            "task_04_backend_engineer": "backend_contract_v1",
            "task_unrelated_log": "logging_cfg_v1",
        },
    )
    t19 = _make_task(
        "task_19_migration_engineer", "migration_engineer",
        assumptions=["migration_wave_1"],
        upstream_outputs={"task_04_backend_engineer": "backend_contract_v1"},
    )
    t_unaff = _make_task(
        "task_unaff", "documentation_engineer",
        assumptions=["logging_v1"],
        upstream_outputs={"task_unrelated_log": "logging_cfg_v1"},
    )

    r17 = asyncio.create_task(dispatcher.dispatch_task(t17, workflow_id=uuid.uuid4()))
    r19 = asyncio.create_task(dispatcher.dispatch_task(t19, workflow_id=uuid.uuid4()))
    r_unaff = asyncio.create_task(dispatcher.dispatch_task(t_unaff, workflow_id=uuid.uuid4()))

    await asyncio.wait_for(
        asyncio.gather(
            ai.in_llm_started["task_17_dependency_impact_analyst"].wait(),
            ai.in_llm_started["task_19_migration_engineer"].wait(),
            ai.in_llm_started["task_unaff"].wait(),
        ),
        timeout=3.0,
    )

    # E: ONLY replacement_assumption supplied — NO refreshed backend contract!
    coord.invalidate_entity(
        "assumption:auth_protocol_v1",
        reason="auth rotated to v2",
        evidence={"replacement_assumption": "auth_protocol_v2"},
    )

    # B: Derived backend contract MUST be marked INVALIDATED in graph
    assert graph.get_entity("task:task_04_backend_engineer").status == EntityLifecycleStatus.INVALIDATED
    assert graph.get_entity("task:task_unrelated_log").status == EntityLifecycleStatus.CURRENT

    for tid in ("task_17_dependency_impact_analyst", "task_19_migration_engineer", "task_unaff"):
        ai.in_llm_release[tid].set()

    (ok17, arts17, _, _), (ok19, arts19, _, _), (ok_unaff, arts_unaff, _, _) = await asyncio.gather(r17, r19, r_unaff)

    # C & H: Both downstream tasks MUST halt safely without committing stale artifacts
    assert ok17 is False and len(arts17) == 0
    assert ok19 is False and len(arts19) == 0
    assert "task_04_backend_engineer" not in t17.input_data["upstream_outputs"]
    assert "task_04_backend_engineer" not in t19.input_data["upstream_outputs"]

    # F: Unrelated upstream_outputs and unaffected task remain completely untouched
    assert t17.input_data["upstream_outputs"]["task_unrelated_log"] == "logging_cfg_v1"
    assert ok_unaff is True and len(arts_unaff) == 1
    assert t_unaff.input_data["upstream_outputs"]["task_unrelated_log"] == "logging_cfg_v1"
    assert ai.calls["task_unaff"] == 1


@pytest.mark.asyncio
async def test_d_evidence_based_revalidation_allows_safe_downstream_continuation(tmp_path: Path) -> None:
    """D: Revalidating task:task_04_backend_engineer with concrete backend_contract_v2 allows downstream to continue."""
    ai = _TransitiveTestAI()
    dispatcher, graph, coord = _build_stack(tmp_path, ai)
    _seed_step4_graph(graph)

    tid = "task_19_migration_engineer"
    ai.in_llm_started[tid] = asyncio.Event()
    ai.in_llm_release[tid] = asyncio.Event()
    t19 = _make_task(
        tid, "migration_engineer",
        assumptions=["migration_wave_1"],
        upstream_outputs={
            "task_04_backend_engineer": "backend_contract_v1",
            "task_unrelated_log": "logging_cfg_v1",
        },
    )

    r19 = asyncio.create_task(dispatcher.dispatch_task(t19, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started[tid].wait(), timeout=3.0)

    # 1. Invalidate root assumption
    coord.invalidate_entity(
        "assumption:auth_protocol_v1",
        reason="auth rotated to v2",
        evidence={"replacement_assumption": "auth_protocol_v2"},
    )
    # 2. Independently revalidate derived backend contract with concrete new evidence
    coord.revalidate_entity(
        "task:task_04_backend_engineer",
        reason="regenerated against auth_protocol_v2",
        evidence={"refreshed_value": "backend_contract_v2", "assumption_version": 2},
    )
    assert graph.get_entity("task:task_04_backend_engineer").status == EntityLifecycleStatus.REVALIDATED

    ai.in_llm_release[tid].set()
    ok, arts, _, _ = await r19
    assert ok is True
    assert ai.calls[tid] == 2
    assert t19.input_data["upstream_outputs"]["task_04_backend_engineer"] == "backend_contract_v2"
    assert t19.input_data["upstream_outputs"]["task_unrelated_log"] == "logging_cfg_v1"
    assert "backend_contract_v2" in str(getattr(arts[0], "content", ""))
    assert "backend_contract_v1" not in str(getattr(arts[0], "content", ""))
    assert coord.get_in_flight_handle(tid) is None


@pytest.mark.asyncio
async def test_g_i_multilevel_transitive_propagation_and_idempotency(tmp_path: Path) -> None:
    """G & I: 3-level transitive chain propagates once per task; duplicate & stale events ignored."""
    ai = _TransitiveTestAI()
    dispatcher, graph, coord = _build_stack(tmp_path, ai)

    graph.record_context_dependencies(task_id="t1", assumptions=["root_a"])
    graph.record_context_dependencies(task_id="t2", upstream_outputs={"t1": "out_1"})
    graph.record_context_dependencies(task_id="t3", upstream_outputs={"t2": "out_2"})

    notices_by_task: dict[str, int] = {"t1": 0, "t2": 0, "t3": 0}
    for tid in ("t1", "t2", "t3"):
        coord.subscribe_task(tid, lambda n, _t=tid: notices_by_task.__setitem__(_t, notices_by_task[_t] + 1))

    ev1, impact1 = coord.invalidate_entity("assumption:root_a", reason="root changed")
    assert set(impact1.affected_tasks) == {"t1", "t2", "t3"}
    assert notices_by_task == {"t1": 1, "t2": 1, "t3": 1}

    # All transitive entities marked INVALIDATED without removing edges
    assert graph.get_entity("task:t1").status == EntityLifecycleStatus.INVALIDATED
    assert graph.get_entity("task:t2").status == EntityLifecycleStatus.INVALIDATED
    assert graph.get_entity("task:t3").status == EntityLifecycleStatus.INVALIDATED
    assert len(graph.get_dependencies_of("task:t3")) == 1

    # I: Duplicate & out-of-order events ignored
    assert coord.handle_invalidation_event(ev1) is None
    stale_ev = ev1.model_copy(update={"event_id": uuid.uuid4(), "sequence_version": 0})
    assert coord.handle_invalidation_event(stale_ev) is None
    assert notices_by_task == {"t1": 1, "t2": 1, "t3": 1}


@pytest.mark.asyncio
async def test_j_k_cancel_exception_and_path_containment_preserved(tmp_path: Path) -> None:
    """J & K: Cancellation cleans up in-flight handles; symlink/traversal containment preserved."""
    ws = tmp_path / "ws"
    ws.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET_VALUE", encoding="utf-8")
    (ws / "bad_link.txt").symlink_to(secret)

    # K: Symlink escape rejected
    ai_sec = _TransitiveTestAI()
    dispatcher_sec, graph_sec, coord_sec = _build_stack(ws, ai_sec)
    from autoforge_execution.dependency_graph import DependencyType
    graph_sec.record_dependency(
        source_entity="file:bad_link.txt",
        dependent_entity="task:t_sec",
        dependency_type=DependencyType.READS_SOURCE_FILE,
        task_id="t_sec",
    )
    ai_sec.in_llm_started["t_sec"] = asyncio.Event()
    ai_sec.in_llm_release["t_sec"] = asyncio.Event()
    r_sec = asyncio.create_task(dispatcher_sec.dispatch_task(_make_task("t_sec", "backend_engineer"), workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai_sec.in_llm_started["t_sec"].wait(), timeout=3.0)
    h_sec = coord_sec.get_in_flight_handle("t_sec")
    coord_sec.invalidate_entity("file:bad_link.txt", reason="escape")
    ai_sec.in_llm_release["t_sec"].set()
    ok_sec, arts_sec, _, _ = await r_sec
    assert ok_sec is False and len(arts_sec) == 0
    assert not any("SECRET_VALUE" in str(v) for v in h_sec.context.file_contents.values())
    assert coord_sec.get_in_flight_handle("t_sec") is None

    # J: Cancellation cleanup
    ai_c = _TransitiveTestAI()
    dispatcher_c, _, coord_c = _build_stack(ws, ai_c)
    cancelled = False

    class _Tok:
        def is_cancelled(self) -> bool:
            return cancelled
        def acknowledge(self) -> None:
            pass

    dispatcher_c._cancellation_lookup = lambda e, p: _Tok()
    ai_c.in_llm_started["t_c"] = asyncio.Event()
    ai_c.in_llm_release["t_c"] = asyncio.Event()
    r_c = asyncio.create_task(dispatcher_c.dispatch_task(_make_task("t_c", "backend_engineer", assumptions=["a1"]), workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai_c.in_llm_started["t_c"].wait(), timeout=3.0)
    coord_c.invalidate_entity("assumption:a1", reason="chg", evidence={"replacement_assumption": "a2"})
    cancelled = True
    ai_c.in_llm_release["t_c"].set()
    ok_c, _, _, w_c = await r_c
    assert ok_c is False and w_c.status == WorkerStatus.CANCELLED
    assert coord_c.get_in_flight_handle("t_c") is None

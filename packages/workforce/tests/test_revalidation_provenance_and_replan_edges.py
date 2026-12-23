"""
Focused regression tests for:
- Fix 1 (A-F): Revalidation evidence version compatibility & fail-closed provenance.
- Fix 2 (G-L): Post-replan dependency edge registration & atomic invalidation ordering.
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

from autoforge_event_platform import EventPlatform
from autoforge_event_platform.adapter import CanonicalEventBus
from autoforge_execution import LoopConfig, WorkspaceEnvironment
from autoforge_execution.context import ExecutionContext
from autoforge_execution.dependency_graph import EntityLifecycleStatus, ExecutionDependencyGraph
from autoforge_execution.invalidation import (
    InvalidationCoordinator,
    TargetedInvalidationNotice,
    reconcile_invalidated_context,
)
from autoforge_execution.models import DiagnosisReport
from autoforge_workforce.dispatch import WorkforceDispatcher
from autoforge_workflows.models import TaskDefinition


def _make_task(task_id: str, worker_type: str = "backend_engineer", **input_data: Any) -> TaskDefinition:
    data = {"verification_commands": [["python3", "-c", "print('ok')"]], **input_data}
    return TaskDefinition(
        task_id=task_id,
        name=f"Task {task_id}",
        description=f"Provenance/replan test for {task_id}",
        task_type=worker_type,
        input_data=data,
    )


class _MultiStageAI:
    """AI provider supporting per-call pause events to test multi-wave invalidation."""

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}
        self.events: dict[str, list[asyncio.Event]] = {}
        self.releases: dict[str, list[asyncio.Event]] = {}

    async def generate_plan(self, context: ExecutionContext) -> str:
        tid = context.task_id
        idx = self.calls.get(tid, 0)
        self.calls[tid] = idx + 1
        if tid in self.events and idx < len(self.events[tid]):
            self.events[tid][idx].set()
        if tid in self.releases and idx < len(self.releases[tid]):
            await self.releases[tid][idx].wait()
        assumptions = (context.input_data or {}).get("assumptions", [])
        return f"Plan call {idx + 1} for {tid} with assumptions={assumptions}"

    async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
        assumptions = (context.input_data or {}).get("assumptions", [])
        return [{"path": f"{context.task_id}.py", "content": f"ASSUMPTIONS = {assumptions!r}\n"}]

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
        max_concurrent_workers=4,
        loop_config=LoopConfig(max_iterations=3, stop_on_first_pass=True),
        dependency_graph=graph,
        invalidation_coordinator=coord,
    )
    return dispatcher, graph, coord


# ── FIX 1 (A-F): Evidence Version Compatibility ───────────────────────────────


def test_fix1_a_valid_current_version_evidence_permits_revalidation(tmp_path: Path) -> None:
    """A: Evidence matching exact current upstream_entity_id and upstream_version permits revalidation."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_be", assumptions=["auth_v1"])
    graph.record_context_dependencies(task_id="t_mig", upstream_outputs={"t_be": "contract_v1"})

    ev, _ = coord.invalidate_entity(
        "assumption:auth_v1",
        reason="rotated to v2",
        evidence={"replacement_assumption": "auth_v2"},
    )
    current_ver = graph.get_entity("assumption:auth_v1").version
    assert current_ver == 2

    coord.revalidate_entity(
        "task:t_be",
        reason="regenerated for auth_v1 v2",
        upstream_entity_id="assumption:auth_v1",
        upstream_version=current_ver,
        evidence={"refreshed_value": "contract_v2"},
    )

    ctx = ExecutionContext(
        task_id="t_mig",
        task_name="mig",
        workspace_root=tmp_path,
        input_data={"upstream_outputs": {"t_be": "contract_v1"}},
    )
    notice = TargetedInvalidationNotice(
        entity_id="assumption:auth_v1",
        reason="rotated",
        previous_version=1,
        new_version=current_ver,
        affected_parts=["assumption:auth_v1", "task:t_be", "task:t_mig"],
        evidence={"replacement_assumption": "auth_v2"},
        recommended_action="reconsider",
    )
    res = reconcile_invalidated_context(ctx, [notice], dependency_graph=graph, invalidation_coordinator=coord)
    assert res.can_safely_continue is True
    assert ctx.input_data["upstream_outputs"]["t_be"] == "contract_v2"


@pytest.mark.parametrize(
    "case_name,evidence_payload",
    [
        ("B_older_version", {"refreshed_upstream_outputs": {"t_be": {"upstream_entity_id": "assumption:auth_v1", "upstream_version": 1, "derived_entity_id": "task:t_be", "refreshed_value": "contract_old"}}}),
        ("C_wrong_upstream_entity", {"refreshed_upstream_outputs": {"t_be": {"upstream_entity_id": "assumption:other", "upstream_version": 2, "derived_entity_id": "task:t_be", "refreshed_value": "contract_wrong"}}}),
        ("D_raw_string_no_provenance", {"refreshed_upstream_outputs": {"t_be": "contract_unprovenanced"}}),
        ("D_dict_missing_version", {"refreshed_upstream_outputs": {"t_be": {"upstream_entity_id": "assumption:auth_v1", "refreshed_value": "contract_no_ver"}}}),
        ("F_root_replacement_only", {"replacement_assumption": "auth_v2"}),
    ],
)
def test_fix1_b_c_d_f_rejects_stale_mismatched_or_unprovenanced_evidence(
    tmp_path: Path, case_name: str, evidence_payload: dict[str, Any]
) -> None:
    """B, C, D, F: Stale version, wrong entity, missing provenance, or root replacement alone MUST fail closed."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_be", assumptions=["auth_v1"])
    graph.record_context_dependencies(task_id="t_mig", upstream_outputs={"t_be": "contract_v1"})

    coord.invalidate_entity("assumption:auth_v1", reason="rotated to v2")
    assert graph.get_entity("assumption:auth_v1").version == 2

    ctx = ExecutionContext(
        task_id="t_mig",
        task_name="mig",
        workspace_root=tmp_path,
        input_data={"upstream_outputs": {"t_be": "contract_v1"}},
    )
    notice = TargetedInvalidationNotice(
        entity_id="assumption:auth_v1",
        reason="rotated",
        previous_version=1,
        new_version=2,
        affected_parts=["assumption:auth_v1", "task:t_be", "task:t_mig"],
        evidence=evidence_payload,
        recommended_action="reconsider",
    )
    res = reconcile_invalidated_context(ctx, [notice], dependency_graph=graph, invalidation_coordinator=coord)
    assert res.can_safely_continue is False, f"{case_name} must fail closed"
    assert "t_be" not in ctx.input_data["upstream_outputs"]
    assert "task:t_be" in res.unresolvable_entities


def test_fix1_e_subsequent_invalidation_makes_previous_evidence_unusable(tmp_path: Path) -> None:
    """E: Evidence bound to v2 becomes unusable once assumption:auth_v1 is invalidated again (v3)."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_be", assumptions=["auth_v1"])
    graph.record_context_dependencies(task_id="t_mig", upstream_outputs={"t_be": "contract_v1"})

    coord.invalidate_entity("assumption:auth_v1", reason="v1->v2")
    assert graph.get_entity("assumption:auth_v1").version == 2
    coord.revalidate_entity(
        "task:t_be",
        upstream_entity_id="assumption:auth_v1",
        upstream_version=2,
        evidence={"refreshed_value": "contract_v2"},
    )

    # Now invalidate assumption:auth_v1 AGAIN -> version 3
    coord.invalidate_entity("assumption:auth_v1", reason="v2->v3")
    assert graph.get_entity("assumption:auth_v1").version == 3
    assert graph.get_entity("task:t_be").status == EntityLifecycleStatus.INVALIDATED

    # Even if caller replays v2 evidence via revalidation_sources, MUST be rejected
    ctx = ExecutionContext(
        task_id="t_mig",
        task_name="mig",
        workspace_root=tmp_path,
        input_data={"upstream_outputs": {"t_be": "contract_v2"}},
        metadata={
            "revalidation_sources": {
                "task:t_be": {
                    "upstream_entity_id": "assumption:auth_v1",
                    "upstream_version": 2,
                    "derived_entity_id": "task:t_be",
                    "refreshed_value": "contract_v2",
                }
            }
        },
    )
    notice = TargetedInvalidationNotice(
        entity_id="assumption:auth_v1",
        reason="v2->v3",
        previous_version=2,
        new_version=3,
        affected_parts=["assumption:auth_v1", "task:t_be", "task:t_mig"],
        evidence={},
        recommended_action="reconsider",
    )
    res = reconcile_invalidated_context(ctx, [notice], dependency_graph=graph, invalidation_coordinator=coord)
    assert res.can_safely_continue is False
    assert "t_be" not in ctx.input_data["upstream_outputs"]


# ── FIX 2 (G-L): Post-Replan Dependency Registration ──────────────────────────


@pytest.mark.asyncio
async def test_fix2_g_h_i_k_replan_registers_new_edge_and_subsequent_invalidation_reaches_worker_and_transitive(
    tmp_path: Path,
) -> None:
    """G, H, I, K: Adopting auth_v2 registers assumption:auth_v2 -> task:t_w; later invalidating
    auth_v2 reaches t_w AND its transitive dependent task:t_down, while unrelated stays untouched."""
    ai = _MultiStageAI()
    ai.events["t_w"] = [asyncio.Event(), asyncio.Event()]
    ai.releases["t_w"] = [asyncio.Event(), asyncio.Event()]

    dispatcher, graph, coord = _build_stack(tmp_path, ai)
    # Transitive dependent of t_w and an unrelated task
    graph.record_context_dependencies(task_id="t_down", upstream_outputs={"t_w": "w_out_v1"})
    graph.record_context_dependencies(task_id="t_unrel", assumptions=["logging_v1"])

    down_notices: list[TargetedInvalidationNotice] = []
    unrel_notices: list[TargetedInvalidationNotice] = []
    coord.subscribe_task("t_down", lambda n: down_notices.append(n))
    coord.subscribe_task("t_unrel", lambda n: unrel_notices.append(n))

    t_w = _make_task("t_w", "backend_engineer", assumptions=["auth_v1"])
    run_w = asyncio.create_task(dispatcher.dispatch_task(t_w, workflow_id=uuid.uuid4()))

    # Wait until call 1 starts
    await asyncio.wait_for(ai.events["t_w"][0].wait(), timeout=3.0)
    # Wave 1 invalidation: replace auth_v1 -> auth_v2
    coord.invalidate_entity(
        "assumption:auth_v1",
        reason="v1->v2",
        evidence={"replacement_assumption": "auth_v2"},
    )
    ai.releases["t_w"][0].set()

    # Wait until call 2 (replan with auth_v2) starts
    await asyncio.wait_for(ai.events["t_w"][1].wait(), timeout=3.0)

    # G: New dependency edge assumption:auth_v2 -> task:t_w MUST be registered (and old preserved)
    deps_of_tw = {e.source_entity for e in graph.get_dependencies_of("task:t_w")}
    assert "assumption:auth_v2" in deps_of_tw
    assert "assumption:auth_v1" in deps_of_tw  # historical edge preserved

    # H & I: Wave 2 invalidation of auth_v2 MUST reach running t_w AND transitive t_down
    down_notices.clear()
    _, impact2 = coord.invalidate_entity("assumption:auth_v2", reason="v2 revoked")
    assert "t_w" in impact2.affected_tasks
    assert "t_down" in impact2.affected_tasks
    assert "t_unrel" not in impact2.affected_tasks
    assert len(down_notices) == 1
    assert len(unrel_notices) == 0

    ai.releases["t_w"][1].set()
    ok, arts, eval_res, worker = await run_w
    assert ok is False
    assert eval_res is not None
    assert any("Cannot safely continue" in f for f in eval_res.failures)
    assert len(arts) == 0
    assert coord.get_in_flight_handle("t_w") is None
    assert getattr(worker, "_invalidation_coordinator", None) is None


def test_fix2_j_rejected_replan_does_not_register_dependency_edges(tmp_path: Path) -> None:
    """J: When replanning is rejected (unresolvable entity), no replacement edge is registered."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_rej", assumptions=["a1", "b1"])

    ctx = ExecutionContext(
        task_id="t_rej",
        task_name="rej",
        workspace_root=tmp_path,
        input_data={"assumptions": ["a1", "b1"]},
    )
    notices = [
        TargetedInvalidationNotice(
            entity_id="assumption:a1",
            reason="a1->a2",
            previous_version=1,
            new_version=2,
            affected_parts=["assumption:a1"],
            evidence={"replacement_assumption": "a2"},
            recommended_action="reconsider",
        ),
        TargetedInvalidationNotice(
            entity_id="assumption:b1",
            reason="b1 revoked without replacement",
            previous_version=1,
            new_version=2,
            affected_parts=["assumption:b1"],
            evidence={},
            recommended_action="reconsider",
        ),
    ]
    res = reconcile_invalidated_context(ctx, notices, dependency_graph=graph, invalidation_coordinator=coord)
    assert res.can_safely_continue is False
    deps_of_trej = {e.source_entity for e in graph.get_dependencies_of("task:t_rej")}
    assert "assumption:a2" not in deps_of_trej


def test_fix2_l_concurrent_invalidation_cannot_slip_between_adoption_and_registration(tmp_path: Path) -> None:
    """L: Holding coord._lock across reconciliation + edge registration prevents concurrent invalidation
    from missing the newly adopted edge."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_conc", assumptions=["c1"])

    ctx = ExecutionContext(
        task_id="t_conc",
        task_name="conc",
        workspace_root=tmp_path,
        input_data={"assumptions": ["c1"]},
    )
    coord.register_in_flight("t_conc", "w_conc", ctx)
    notice = TargetedInvalidationNotice(
        entity_id="assumption:c1",
        reason="c1->c2",
        previous_version=1,
        new_version=2,
        affected_parts=["assumption:c1"],
        evidence={"replacement_assumption": "c2"},
        recommended_action="reconsider",
    )

    impact_holder: list[Any] = []
    started = threading.Event()

    def _concurrent_invalidate() -> None:
        started.set()
        _, imp = coord.invalidate_entity("assumption:c2", reason="c2 revoked concurrently")
        impact_holder.append(imp)

    with coord._lock:
        t = threading.Thread(target=_concurrent_invalidate)
        t.start()
        started.wait(timeout=2.0)
        res = reconcile_invalidated_context(ctx, [notice], dependency_graph=graph, invalidation_coordinator=coord)
        assert res.can_safely_continue is True

    t.join(timeout=2.0)
    assert len(impact_holder) == 1
    assert "t_conc" in impact_holder[0].affected_tasks
    handle = coord.get_in_flight_handle("t_conc")
    assert handle is not None and len(handle.notices) == 1
    assert handle.notices[0].entity_id == "assumption:c2"
    coord.unregister_in_flight("t_conc")


# ── Final Hardening: revalidate_entity() State Integrity Tests (A-D) ──────────


def test_hardening_a_b_c_d_revalidate_entity_rejects_bad_evidence_without_mutating_state() -> None:
    """Proves A (evidence=None), B (missing provenance), C (stale version) raise ValueError
    without mutating entity status/version/metadata, while D (valid current-version evidence) succeeds."""
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph)
    graph.record_context_dependencies(task_id="t_be", assumptions=["auth_v1"])

    coord.invalidate_entity("assumption:auth_v1", reason="v1->v2")
    assert graph.get_entity("assumption:auth_v1").version == 2
    before_ent = graph.get_entity("task:t_be")
    assert before_ent.status == EntityLifecycleStatus.INVALIDATED
    before_ver = before_ent.version
    before_meta = dict(before_ent.metadata)

    # A: evidence=None cannot mark an entity REVALIDATED
    with pytest.raises(ValueError, match="non-empty evidence"):
        coord.revalidate_entity("task:t_be", evidence=None)
    assert graph.get_entity("task:t_be").status == EntityLifecycleStatus.INVALIDATED
    assert graph.get_entity("task:t_be").version == before_ver
    assert graph.get_entity("task:t_be").metadata == before_meta

    # B: missing provenance (no upstream_version / no refreshed_value / mismatched derived_entity_id)
    for bad_ev in (
        {"refreshed_value": "contract_v2"},
        {"upstream_entity_id": "assumption:auth_v1", "upstream_version": 2},
        {"upstream_entity_id": "assumption:auth_v1", "upstream_version": 2, "derived_entity_id": "task:other", "refreshed_value": "contract_v2"},
        {"upstream_entity_id": "assumption:missing", "upstream_version": 2, "refreshed_value": "contract_v2"},
    ):
        with pytest.raises(ValueError, match="missing, stale, or mismatched provenance"):
            coord.revalidate_entity("task:t_be", evidence=bad_ev)
        ent = graph.get_entity("task:t_be")
        assert ent.status == EntityLifecycleStatus.INVALIDATED
        assert ent.version == before_ver
        assert ent.metadata == before_meta

    # C: stale upstream version (1 != current 2) cannot mutate entity state
    with pytest.raises(ValueError, match="missing, stale, or mismatched provenance"):
        coord.revalidate_entity(
            "task:t_be",
            upstream_entity_id="assumption:auth_v1",
            upstream_version=1,
            evidence={"derived_entity_id": "task:t_be", "refreshed_value": "contract_v2"},
        )
    ent = graph.get_entity("task:t_be")
    assert ent.status == EntityLifecycleStatus.INVALIDATED
    assert ent.version == before_ver
    assert ent.metadata == before_meta

    # D: valid current-version evidence succeeds
    ev = coord.revalidate_entity(
        "task:t_be",
        upstream_entity_id="assumption:auth_v1",
        upstream_version=2,
        evidence={"derived_entity_id": "task:t_be", "refreshed_value": "contract_v2"},
    )
    assert ev.new_version == before_ver + 1
    after_ent = graph.get_entity("task:t_be")
    assert after_ent.status == EntityLifecycleStatus.REVALIDATED
    assert after_ent.metadata["refreshed_value"] == "contract_v2"
    assert after_ent.metadata["upstream_version"] == 2

"""
Integration tests for cooperative active-worker invalidation (A-M)
using WorkforceDispatcher, ExecutionDependencyGraph, InvalidationCoordinator,
and actual WorkforceWorker / EngineeringLoop execution.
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
from autoforge_execution.dependency_graph import ExecutionDependencyGraph
from autoforge_execution.invalidation import InvalidationCoordinator
from autoforge_execution.models import ArtifactRecord, DiagnosisReport, EvaluationResult, WorkerStatus
from autoforge_workforce.dispatch import WorkforceDispatcher
from autoforge_workflows.models import TaskDefinition


def _make_task(task_id: str, worker_type: str = "backend_engineer", **input_data: Any) -> TaskDefinition:
    data = {"verification_commands": [["python3", "-c", "print('ok')"]], **input_data}
    return TaskDefinition(
        task_id=task_id,
        name=f"Task {task_id}",
        description=f"Cooperative invalidation test for {task_id}",
        task_type=worker_type,
        input_data=data,
    )


class _CooperativeTestAI:
    """Deterministic AI provider that records plans, files, and calls per task."""

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}
        self.in_llm_started: dict[str, asyncio.Event] = {}
        self.in_llm_release: dict[str, asyncio.Event] = {}
        self.on_generate_impl: Any = None

    async def generate_plan(self, context: ExecutionContext) -> str:
        self.calls[context.task_id] = self.calls.get(context.task_id, 0) + 1
        assumptions = (context.input_data or {}).get("assumptions", [])
        return f"Plan for {context.task_id} with assumptions={assumptions}"

    async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
        if context.task_id in self.in_llm_started:
            self.in_llm_started[context.task_id].set()
        if context.task_id in self.in_llm_release:
            await self.in_llm_release[context.task_id].wait()
        if self.on_generate_impl is not None:
            self.on_generate_impl(context)
        assumptions = (context.input_data or {}).get("assumptions", [])
        if "auth_v1" in assumptions:
            return [{"path": f"{context.task_id}_out.py", "content": "AUTH = 'stale_v1'\n"}]
        if "auth_v2" in assumptions:
            return [{"path": f"{context.task_id}_out.py", "content": "AUTH = 'fresh_v2'\n"}]
        return [{"path": f"{context.task_id}_out.py", "content": "MODE = 'unaffected'\n"}]

    async def diagnose_failure(self, context: ExecutionContext, failure_evidence: dict[str, Any]) -> DiagnosisReport:
        return DiagnosisReport(root_cause="test failure")

    async def generate_repair(self, context: ExecutionContext, diagnosis: DiagnosisReport) -> list[dict[str, Any]]:
        return []


def _build_stack(tmp_path: Path, ai: Any, max_workers: int = 4) -> tuple[WorkforceDispatcher, ExecutionDependencyGraph, InvalidationCoordinator, CanonicalEventBus]:
    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus, schema_registry=platform.schema_registry)
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph, event_sink=bus)
    env = WorkspaceEnvironment(tmp_path)
    dispatcher = WorkforceDispatcher(
        env,
        ai,
        max_concurrent_workers=max_workers,
        loop_config=LoopConfig(max_iterations=2, stop_on_first_pass=True),
        dependency_graph=graph,
        invalidation_coordinator=coord,
    )
    return dispatcher, graph, coord, bus


@pytest.mark.asyncio
async def test_a_b_c_d_g_m_affected_consumes_refreshes_discards_stale_and_unaffected_untouched(tmp_path: Path) -> None:
    """Tests A, B, C, D, G, K, M through real WorkforceDispatcher + BackendLoop."""
    ai = _CooperativeTestAI()
    ai.in_llm_started["t_aff"] = asyncio.Event()
    ai.in_llm_release["t_aff"] = asyncio.Event()
    ai.in_llm_started["t_unaff"] = asyncio.Event()
    ai.in_llm_release["t_unaff"] = asyncio.Event()

    dispatcher, graph, coord, _ = _build_stack(tmp_path, ai)
    wf_id = uuid.uuid4()

    t_aff = _make_task("t_aff", "backend_engineer", assumptions=["auth_v1", "logging_v1"])
    t_unaff = _make_task("t_unaff", "backend_engineer", assumptions=["logging_v1"])

    run_aff = asyncio.create_task(dispatcher.dispatch_task(t_aff, workflow_id=wf_id))
    run_unaff = asyncio.create_task(dispatcher.dispatch_task(t_unaff, workflow_id=wf_id))

    await asyncio.wait_for(
        asyncio.gather(ai.in_llm_started["t_aff"].wait(), ai.in_llm_started["t_unaff"].wait()),
        timeout=3.0,
    )

    # G: Invalidation arrives WHILE both tasks are inside generate_implementation LLM call
    coord.invalidate_entity(
        "assumption:auth_v1",
        reason="Rotated to auth_v2",
        evidence={"replacement_assumption": "auth_v2"},
    )

    # Release both LLM calls
    ai.in_llm_release["t_aff"].set()
    ai.in_llm_release["t_unaff"].set()

    (ok_aff, arts_aff, _, _), (ok_unaff, arts_unaff, _, _) = await asyncio.gather(run_aff, run_unaff)

    # A & C: Affected worker consumed invalidation, discarded stale_v1, and produced fresh_v2
    assert ok_aff is True
    assert (tmp_path / "t_aff_out.py").read_text(encoding="utf-8") == "AUTH = 'fresh_v2'\n"
    assert not any("stale_v1" in str(getattr(a, "content", "") or "") for a in arts_aff)
    # D: Unrelated assumption logging_v1 was preserved alongside refreshed auth_v2
    assert "logging_v1" in t_aff.input_data["assumptions"]
    assert "auth_v2" in t_aff.input_data["assumptions"]
    assert "auth_v1" not in t_aff.input_data["assumptions"]
    assert ai.calls["t_aff"] == 2  # initial + 1 cooperative replan

    # B & M: Unaffected worker continued without interruption or restart
    assert ok_unaff is True
    assert ai.calls["t_unaff"] == 1
    assert (tmp_path / "t_unaff_out.py").read_text(encoding="utf-8") == "MODE = 'unaffected'\n"

    # K: All in-flight handles unregistered
    assert coord.get_in_flight_handle("t_aff") is None
    assert coord.get_in_flight_handle("t_unaff") is None


@pytest.mark.asyncio
async def test_d_file_context_selective_refresh_preserves_unrelated_files(tmp_path: Path) -> None:
    """Test D: file entity invalidation refreshes only the changed file from disk."""
    (tmp_path / "cfg.py").write_text("VAL = 1\n", encoding="utf-8")
    (tmp_path / "keep.py").write_text("KEEP = True\n", encoding="utf-8")

    ai = _CooperativeTestAI()
    ai.in_llm_started["t_file"] = asyncio.Event()
    ai.in_llm_release["t_file"] = asyncio.Event()

    dispatcher, graph, coord, _ = _build_stack(tmp_path, ai)
    t_file = _make_task("t_file", "backend_engineer", files=["cfg.py", "keep.py"])
    graph.register_entity("file:cfg.py", entity_type="file", content="VAL = 1\n")
    graph.record_dependency(
        source_entity="file:cfg.py",
        dependent_entity="task:t_file",
        dependency_type=__import__("autoforge_execution.dependency_graph", fromlist=["DependencyType"]).DependencyType.READS_SOURCE_FILE,
        task_id="t_file",
    )

    run_task = asyncio.create_task(dispatcher.dispatch_task(t_file, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started["t_file"].wait(), timeout=3.0)

    handle = coord.get_in_flight_handle("t_file")
    assert handle is not None
    handle.context.file_contents["cfg.py"] = "VAL = 1\n"
    handle.context.file_contents["keep.py"] = "KEEP = True\n"

    # Update cfg.py on disk and invalidate file:cfg.py
    (tmp_path / "cfg.py").write_text("VAL = 2\n", encoding="utf-8")
    coord.invalidate_entity("file:cfg.py", reason="cfg.py updated on disk")

    ai.in_llm_release["t_file"].set()
    ok, _, _, _ = await run_task
    assert ok is True
    assert handle.context.file_contents["cfg.py"] == "VAL = 2\n"
    assert handle.context.file_contents["keep.py"] == "KEEP = True\n"
    assert coord.get_in_flight_handle("t_file") is None


@pytest.mark.asyncio
async def test_e_f_multiple_invalidations_and_duplicate_stale_idempotency(tmp_path: Path) -> None:
    """Tests E & F: multiple distinct invalidations consumed without loss; duplicate/stale ignored."""
    ai = _CooperativeTestAI()
    ai.in_llm_started["t_multi"] = asyncio.Event()
    ai.in_llm_release["t_multi"] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    t_multi = _make_task("t_multi", "backend_engineer", assumptions=["a1"], configs=["c1"])

    run_task = asyncio.create_task(dispatcher.dispatch_task(t_multi, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started["t_multi"].wait(), timeout=3.0)

    ev1, _ = coord.invalidate_entity("assumption:a1", reason="a1->a2", evidence={"replacement_assumption": "a2"})
    ev2, _ = coord.invalidate_entity("config:c1", reason="c1->c2", evidence={"replacement_config": "c2"})
    # F: Duplicate and stale out-of-order events must be ignored
    assert coord.handle_invalidation_event(ev1) is None
    stale_ev = ev2.model_copy(update={"event_id": uuid.uuid4(), "sequence_version": 0})
    assert coord.handle_invalidation_event(stale_ev) is None

    ai.in_llm_release["t_multi"].set()
    ok, _, _, _ = await run_task
    assert ok is True
    assert "a2" in t_multi.input_data["assumptions"]
    assert "c2" in t_multi.input_data["configs"]
    assert ai.calls["t_multi"] == 2  # single replan consumed both pending notices
    assert coord.get_in_flight_handle("t_multi") is None


@pytest.mark.asyncio
async def test_h_insufficient_replacement_evidence_refuses_unsafe_continuation(tmp_path: Path) -> None:
    """Test H: when invalidated assumption has no fresh replacement, worker halts safely."""
    ai = _CooperativeTestAI()
    ai.in_llm_started["t_unsafe"] = asyncio.Event()
    ai.in_llm_release["t_unsafe"] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    t_unsafe = _make_task("t_unsafe", "backend_engineer", assumptions=["auth_v1"])

    run_task = asyncio.create_task(dispatcher.dispatch_task(t_unsafe, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started["t_unsafe"].wait(), timeout=3.0)

    # Invalidate WITHOUT replacement evidence
    coord.invalidate_entity("assumption:auth_v1", reason="auth_v1 revoked, no replacement")
    ai.in_llm_release["t_unsafe"].set()

    ok, arts, eval_res, worker = await run_task
    assert ok is False
    assert eval_res is not None
    assert any("Cannot safely continue" in f for f in eval_res.failures)
    assert not (tmp_path / "t_unsafe_out.py").exists()  # stale output NOT written
    assert len(arts) == 0  # stale artifact NOT committed
    assert coord.get_in_flight_handle("t_unsafe") is None


@pytest.mark.asyncio
async def test_i_cancellation_during_invalidation_cleans_up(tmp_path: Path) -> None:
    """Test I: cancellation while invalidated cleans up in-flight handle."""
    ai = _CooperativeTestAI()
    ai.in_llm_started["t_cancel"] = asyncio.Event()
    ai.in_llm_release["t_cancel"] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    cancelled = False

    class _Tok:
        def is_cancelled(self) -> bool:
            return cancelled
        def acknowledge(self) -> None:
            pass

    dispatcher._cancellation_lookup = lambda exec_id, proj_id: _Tok()
    t_cancel = _make_task("t_cancel", "backend_engineer", assumptions=["auth_v1"])

    run_task = asyncio.create_task(dispatcher.dispatch_task(t_cancel, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started["t_cancel"].wait(), timeout=3.0)

    coord.invalidate_entity("assumption:auth_v1", reason="rotated", evidence={"replacement_assumption": "auth_v2"})
    cancelled = True
    ai.in_llm_release["t_cancel"].set()

    ok, _, _, worker = await run_task
    assert ok is False
    assert worker.status == WorkerStatus.CANCELLED
    assert coord.get_in_flight_handle("t_cancel") is None


@pytest.mark.asyncio
async def test_j_exception_during_revalidation_cleans_up(tmp_path: Path) -> None:
    """Test J: exception during revalidation/execution still unregisters in-flight handle."""
    ai = _CooperativeTestAI()
    ai.in_llm_started["t_exc"] = asyncio.Event()
    ai.in_llm_release["t_exc"] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)

    def _boom_reconcile(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("revalidation failure")

    import autoforge_execution.invalidation as inv_mod
    orig = inv_mod.reconcile_invalidated_context
    inv_mod.reconcile_invalidated_context = _boom_reconcile  # type: ignore[assignment]
    try:
        t_exc = _make_task("t_exc", "backend_engineer", assumptions=["auth_v1"])
        run_task = asyncio.create_task(dispatcher.dispatch_task(t_exc, workflow_id=uuid.uuid4()))
        await asyncio.wait_for(ai.in_llm_started["t_exc"].wait(), timeout=3.0)

        coord.invalidate_entity("assumption:auth_v1", reason="rotated", evidence={"replacement_assumption": "auth_v2"})
        ai.in_llm_release["t_exc"].set()

        with pytest.raises(RuntimeError, match="revalidation failure"):
            await run_task
        assert coord.get_in_flight_handle("t_exc") is None
    finally:
        inv_mod.reconcile_invalidated_context = orig  # type: ignore[assignment]


@pytest.mark.asyncio
async def test_l_repeated_invalidation_cannot_cause_infinite_replan_loop(tmp_path: Path) -> None:
    """Test L: repeated invalidations hit max_invalidation_replans bound and halt safely."""
    ai = _CooperativeTestAI()
    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)

    counter = 0

    def _invalidate_every_call(ctx: ExecutionContext) -> None:
        nonlocal counter
        counter += 1
        coord.invalidate_entity(
            "assumption:auth_v1",
            reason=f"churn_{counter}",
            evidence={"replacement_assumption": "auth_v1"},
        )

    ai.on_generate_impl = _invalidate_every_call
    t_loop = _make_task("t_loop", "backend_engineer", assumptions=["auth_v1"])

    ok, arts, eval_res, _ = await dispatcher.dispatch_task(t_loop, workflow_id=uuid.uuid4())
    assert ok is False
    assert eval_res is not None
    assert any("Exceeded maximum invalidation re-plan attempts" in f for f in eval_res.failures)
    assert ai.calls["t_loop"] <= 3
    assert len(arts) == 0
    assert coord.get_in_flight_handle("t_loop") is None


# ── Fix 1: Path Containment & Security Tests ──────────────────────────────────


@pytest.mark.asyncio
async def test_fix1_path_containment_rejects_traversal_absolute_and_symlink_escapes(tmp_path: Path) -> None:
    """Fix 1: ../ traversal, absolute path, and outside symlink escapes are rejected."""
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside_file = tmp_path / "secret_outside.txt"
    outside_file.write_text("TOP_SECRET_DATA", encoding="utf-8")

    # Symlink inside workspace pointing outside workspace
    escape_link = ws / "escape_link.txt"
    escape_link.symlink_to(outside_file)

    for case_name, bad_entity in [
        ("traversal", "file:../secret_outside.txt"),
        ("absolute", f"file:{outside_file}"),
        ("symlink", "file:escape_link.txt"),
    ]:
        ai = _CooperativeTestAI()
        ai.in_llm_started[f"t_{case_name}"] = asyncio.Event()
        ai.in_llm_release[f"t_{case_name}"] = asyncio.Event()

        dispatcher, graph, coord, _ = _build_stack(ws, ai)
        tdef = _make_task(f"t_{case_name}", "backend_engineer")
        from autoforge_execution.dependency_graph import DependencyType
        graph.record_dependency(
            source_entity=bad_entity,
            dependent_entity=f"task:t_{case_name}",
            dependency_type=DependencyType.READS_SOURCE_FILE,
            task_id=f"t_{case_name}",
        )

        run_task = asyncio.create_task(dispatcher.dispatch_task(tdef, workflow_id=uuid.uuid4()))
        await asyncio.wait_for(ai.in_llm_started[f"t_{case_name}"].wait(), timeout=3.0)

        handle = coord.get_in_flight_handle(f"t_{case_name}")
        assert handle is not None
        coord.invalidate_entity(bad_entity, reason=f"attempt {case_name}")
        ai.in_llm_release[f"t_{case_name}"].set()

        ok, arts, eval_res, worker = await run_task
        assert ok is False, f"{case_name} should halt safely"
        assert eval_res is not None
        assert any("Cannot safely continue" in f for f in eval_res.failures)
        assert len(arts) == 0
        # External file contents must NEVER enter context.file_contents
        assert not any("TOP_SECRET_DATA" in str(v) for v in handle.context.file_contents.values())
        assert coord.get_in_flight_handle(f"t_{case_name}") is None
        assert getattr(worker, "_invalidation_coordinator", None) is None


# ── Fix 2: Four Worker Loops Integration Tests ────────────────────────────────


class _LongPlanAI(_CooperativeTestAI):
    """AI provider returning >= 60 chars for SpecializedLoop._is_real_ai_output."""

    async def generate_plan(self, context: ExecutionContext) -> str:
        self.calls[context.task_id] = self.calls.get(context.task_id, 0) + 1
        if context.task_id in self.in_llm_started:
            self.in_llm_started[context.task_id].set()
        if context.task_id in self.in_llm_release:
            await self.in_llm_release[context.task_id].wait()
        assumptions = (context.input_data or {}).get("assumptions", [])
        tag = "FRESH_V2" if "auth_v2" in assumptions else "STALE_V1"
        return f"[{tag}] Detailed plan and architecture output for {context.task_id} covering all components and interfaces."


@pytest.mark.asyncio
@pytest.mark.parametrize("worker_type", ["architecture_engineer", "planning_engineer", "security_engineer", "research_engineer"])
async def test_fix2_specialized_and_custom_loops_cooperative_invalidation(tmp_path: Path, worker_type: str) -> None:
    """Fix 2 + Additional: ArchitectureLoop, PlanningLoop, SecurityLoop (SpecializedLoop), and ResearchLoop."""
    ai = _LongPlanAI()
    tid = f"t_{worker_type}"
    ai.in_llm_started[tid] = asyncio.Event()
    ai.in_llm_release[tid] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    tdef = _make_task(tid, worker_type, assumptions=["auth_v1"])

    run_task = asyncio.create_task(dispatcher.dispatch_task(tdef, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_llm_started[tid].wait(), timeout=3.0)

    coord.invalidate_entity("assumption:auth_v1", reason="rotated", evidence={"replacement_assumption": "auth_v2"})
    # Release initial + replan calls
    ai.in_llm_release[tid].set()

    ok, arts, eval_res, worker = await run_task
    assert ok is True
    assert ai.calls[tid] == 2
    assert len(arts) == 1
    assert "FRESH_V2" in str(getattr(arts[0], "content", ""))
    assert "STALE_V1" not in str(getattr(arts[0], "content", ""))
    assert coord.get_in_flight_handle(tid) is None
    assert getattr(worker, "_invalidation_coordinator", None) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("worker_type", ["architecture_engineer", "planning_engineer", "legacy_systems_research_engineer", "business_rules_analyst"])
async def test_fix2_four_loops_halt_without_replacement_and_preserve_normal_behavior(tmp_path: Path, worker_type: str) -> None:
    """Fix 2: All 4 previously bypassed loops halt when replacement is missing and pass normally otherwise."""
    (tmp_path / "sample.py").write_text("def compute_tax(x):\n    return x * 0.1\n", encoding="utf-8")

    # 1. Normal execution without invalidation
    ai_ok = _LongPlanAI()
    dispatcher_ok, _, coord_ok, _ = _build_stack(tmp_path, ai_ok)
    ok_norm, arts_norm, _, w_norm = await dispatcher_ok.dispatch_task(
        _make_task(f"norm_{worker_type}", worker_type), workflow_id=uuid.uuid4()
    )
    assert ok_norm is True
    assert len(arts_norm) == 1
    assert getattr(w_norm, "_invalidation_coordinator", None) is None

    # 2. With invalidation lacking replacement -> must halt safely with 0 artifacts
    ai_halt = _LongPlanAI()
    dispatcher_halt, _, coord_halt, _ = _build_stack(tmp_path, ai_halt)
    tid = f"halt_{worker_type}"
    tdef = _make_task(tid, worker_type, assumptions=["auth_v1"])

    # Subscribe on dispatch via pre-seeded invalidation right as task starts
    orig_reg = coord_halt.register_in_flight

    def _reg_and_invalidate(task_id: str, worker_id: str, context: Any, **kw: Any) -> Any:
        h = orig_reg(task_id, worker_id, context, **kw)
        if task_id == tid:
            coord_halt.invalidate_entity("assumption:auth_v1", reason="revoked_no_replacement")
        return h

    coord_halt.register_in_flight = _reg_and_invalidate  # type: ignore[method-assign]
    ok_halt, arts_halt, eval_halt, w_halt = await dispatcher_halt.dispatch_task(tdef, workflow_id=uuid.uuid4())
    assert ok_halt is False
    assert eval_halt is not None
    assert any("Cannot safely continue" in f for f in eval_halt.failures)
    assert len(arts_halt) == 0
    assert coord_halt.get_in_flight_handle(tid) is None
    assert getattr(w_halt, "_invalidation_coordinator", None) is None


# ── Fix 3: EngineeringLoop Repair Iterations & Checkpoint 3 Tests ─────────────


class _RepairTestAI(_CooperativeTestAI):
    """AI provider that fails iteration 1 verification, then enters generate_repair."""

    def __init__(self) -> None:
        super().__init__()
        self.repair_calls: dict[str, int] = {}
        self.in_repair_started: dict[str, asyncio.Event] = {}
        self.in_repair_release: dict[str, asyncio.Event] = {}
        self.on_repair: Any = None

    async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
        return [{"path": f"{context.task_id}_app.py", "content": "raise ValueError('fail_iter_1')\n"}]

    async def diagnose_failure(self, context: ExecutionContext, failure_evidence: dict[str, Any]) -> DiagnosisReport:
        return DiagnosisReport(
            root_cause="ValueError in app.py",
            failure_mechanism="raises ValueError",
            affected_files=[f"{context.task_id}_app.py"],
            suggested_fix="print ok",
            confidence_score=0.9,
        )

    async def generate_repair(self, context: ExecutionContext, diagnosis: DiagnosisReport) -> list[dict[str, Any]]:
        tid = context.task_id
        self.repair_calls[tid] = self.repair_calls.get(tid, 0) + 1
        if tid in self.in_repair_started:
            self.in_repair_started[tid].set()
        if tid in self.in_repair_release:
            await self.in_repair_release[tid].wait()
        if self.on_repair is not None:
            self.on_repair(context)
        assumptions = (context.input_data or {}).get("assumptions", [])
        if "auth_v2" in assumptions:
            return [{"path": f"{tid}_app.py", "content": "REPAIRED = 'fresh_v2'\nprint('ok')\n"}]
        return [{"path": f"{tid}_app.py", "content": "REPAIRED = 'stale_v1'\nprint('ok')\n"}]


@pytest.mark.asyncio
async def test_fix3_repair_invalidation_discards_stale_repair_and_replans(tmp_path: Path) -> None:
    """Fix 3 (1, 2, 3): Invalidation during generate_repair discards stale repair and replans with fresh_v2."""
    ai = _RepairTestAI()
    tid = "t_rep_ok"
    ai.in_repair_started[tid] = asyncio.Event()
    ai.in_repair_release[tid] = asyncio.Event()

    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    tdef = _make_task(
        tid,
        "backend_engineer",
        assumptions=["auth_v1"],
        verification_commands=[["python3", f"{tid}_app.py"]],
    )

    run_task = asyncio.create_task(dispatcher.dispatch_task(tdef, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai.in_repair_started[tid].wait(), timeout=3.0)

    coord.invalidate_entity("assumption:auth_v1", reason="rotated", evidence={"replacement_assumption": "auth_v2"})
    ai.in_repair_release[tid].set()

    ok, arts, _, worker = await run_task
    assert ok is True
    assert ai.repair_calls[tid] == 2
    assert (tmp_path / f"{tid}_app.py").read_text(encoding="utf-8") == "REPAIRED = 'fresh_v2'\nprint('ok')\n"
    assert not any("stale_v1" in str(getattr(a, "content", "")) for a in arts)
    assert coord.get_in_flight_handle(tid) is None
    assert getattr(worker, "_invalidation_coordinator", None) is None


@pytest.mark.asyncio
async def test_fix3_repair_invalidation_halts_without_replacement_and_bounds_repeats(tmp_path: Path) -> None:
    """Fix 3 (4, 5): Missing replacement during repair halts safely; repeated invalidation is bounded."""
    # Missing replacement
    ai_miss = _RepairTestAI()
    tid_m = "t_rep_miss"
    ai_miss.in_repair_started[tid_m] = asyncio.Event()
    ai_miss.in_repair_release[tid_m] = asyncio.Event()

    dispatcher_m, _, coord_m, _ = _build_stack(tmp_path, ai_miss)
    t_miss = _make_task(
        tid_m, "backend_engineer", assumptions=["auth_v1"],
        verification_commands=[["python3", f"{tid_m}_app.py"]],
    )
    run_m = asyncio.create_task(dispatcher_m.dispatch_task(t_miss, workflow_id=uuid.uuid4()))
    await asyncio.wait_for(ai_miss.in_repair_started[tid_m].wait(), timeout=3.0)
    coord_m.invalidate_entity("assumption:auth_v1", reason="revoked")
    ai_miss.in_repair_release[tid_m].set()

    ok_m, _, eval_m, _ = await run_m
    assert ok_m is False
    assert eval_m is not None
    assert any("Cannot safely continue" in f for f in eval_m.failures)
    assert "stale_v1" not in (tmp_path / f"{tid_m}_app.py").read_text(encoding="utf-8")
    assert coord_m.get_in_flight_handle(tid_m) is None

    # Repeated invalidation during repair bounded
    ai_rep = _RepairTestAI()
    tid_r = "t_rep_loop"
    dispatcher_r, _, coord_r, _ = _build_stack(tmp_path, ai_rep)
    ai_rep.on_repair = lambda ctx: coord_r.invalidate_entity(
        "assumption:auth_v1", reason="churn", evidence={"replacement_assumption": "auth_v1"}
    )
    t_rep = _make_task(
        tid_r, "backend_engineer", assumptions=["auth_v1"],
        verification_commands=[["python3", f"{tid_r}_app.py"]],
    )
    ok_r, _, eval_r, _ = await dispatcher_r.dispatch_task(t_rep, workflow_id=uuid.uuid4())
    assert ok_r is False
    assert eval_r is not None
    assert any("Exceeded maximum invalidation re-plan attempts" in f for f in eval_r.failures)
    assert ai_rep.repair_calls[tid_r] <= 3
    assert coord_r.get_in_flight_handle(tid_r) is None


@pytest.mark.asyncio
async def test_checkpoint3_invalidation_during_verification_prevents_stale_pass(tmp_path: Path) -> None:
    """Additional: Invalidation arriving during verification command execution prevents stale pass."""
    ai = _CooperativeTestAI()
    dispatcher, _, coord, _ = _build_stack(tmp_path, ai)
    tid = "t_ckpt3"

    # Inject invalidation during command execution by wrapping _env.execute_command once
    orig_exec_cmd = dispatcher._env.execute_command
    fired = False

    async def _exec_and_invalidate(spec: Any) -> Any:
        nonlocal fired
        res = await orig_exec_cmd(spec)
        if not fired:
            fired = True
            coord.invalidate_entity("assumption:auth_v1", reason="stale_during_verify")
        return res

    dispatcher._env.execute_command = _exec_and_invalidate  # type: ignore[method-assign]
    tdef = _make_task(tid, "backend_engineer", assumptions=["auth_v1"])

    ok, _, eval_res, worker = await dispatcher.dispatch_task(tdef, workflow_id=uuid.uuid4())
    assert ok is False
    assert eval_res is not None
    assert any("Cannot safely continue" in f for f in eval_res.failures)
    assert coord.get_in_flight_handle(tid) is None
    assert getattr(worker, "_invalidation_coordinator", None) is None

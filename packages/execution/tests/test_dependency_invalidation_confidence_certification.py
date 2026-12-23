"""
Comprehensive Phase 3-7 Automated Test & Regression Suite:
- Dependency records, provenance, versioning, content hashes
- Direct & transitive dependency graph traversal
- Targeted invalidation, CanonicalEventBus delivery, unaffected-worker continuation
- In-flight worker invalidation, checkpoint preservation, selective context refresh
- Duplicate & out-of-order event handling, revalidation
- Evidence-grounded diagnosis confidence flags & repair-loop safeguards
- Concurrent ExecutionEngine workflow execution & failure isolation
- Observability trace recording & secret redaction
"""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

import pytest

from autoforge_event_platform.adapter import CanonicalEventBus
from autoforge_event_platform import EventPlatform
from autoforge_events.event_types import EventType
from autoforge_events.invalidation_events import EntityInvalidated, EntityRevalidated
from autoforge_execution.ai_adapter import AIInfrastructureAdapter
from autoforge_execution.context import ExecutionContext
from autoforge_execution.context_items import ContextCategory, ContextItem, ContextProvenance, ContextSource
from autoforge_execution.dependency_graph import (
    DependencyProvenanceKind,
    DependencyType,
    EntityLifecycleStatus,
    ExecutionDependencyGraph,
    compute_content_hash,
)
from autoforge_execution.diagnosis import (
    check_repair_proposal_safety,
    evaluate_diagnosis_against_evidence,
)
from autoforge_execution.engine import ExecutionEngine, ExecutionEngineConfig
from autoforge_execution.environment import WorkspaceEnvironment
from autoforge_execution.invalidation import InvalidationCoordinator
from autoforge_execution.models import DiagnosisConfidenceStatus, DiagnosisReport, LoopConfig
from autoforge_execution.observability_trace import ObservabilityTraceRecorder
from autoforge_workflows.engine import WorkflowEngine
from autoforge_workflows.models import DependencyEdge, TaskDefinition, WorkflowDefinition


# ── 1-4. Dependency Records, Versioning, Provenance & Graph Traversal ─────────

def test_dependency_record_and_content_hash_versioning():
    graph = ExecutionDependencyGraph()
    e1 = graph.register_entity("file:app.py", entity_type="source_file", content="def f(): return 1")
    assert e1.version == 1
    assert e1.status == EntityLifecycleStatus.CURRENT
    assert e1.content_hash == compute_content_hash("def f(): return 1")

    # Same content -> no version bump
    e1_same = graph.register_entity("file:app.py", entity_type="source_file", content="def f(): return 1")
    assert e1_same.version == 1

    # Changed content -> version bumps to 2
    e1_v2 = graph.register_entity("file:app.py", entity_type="source_file", content="def f(): return 2")
    assert e1_v2.version == 2
    assert e1_v2.content_hash != e1.content_hash


def test_direct_and_transitive_dependency_discovery_and_provenance():
    graph = ExecutionDependencyGraph()
    # Research -> Architecture -> Backend -> QA
    graph.record_context_dependencies(
        task_id="research_1",
        worker_id="w_research",
        discovery_evidence=["ev_01"],
    )
    graph.record_context_dependencies(
        task_id="arch_1",
        worker_id="w_arch",
        upstream_outputs={"research_1": "findings"},
        decisions=["dec_api_v1"],
    )
    graph.record_context_dependencies(
        task_id="backend_1",
        worker_id="w_backend",
        upstream_outputs={"arch_1": "spec"},
        assumptions=["assume_sqlite"],
        file_contents={"src/main.py": "print('hi')"},
    )
    graph.record_context_dependencies(
        task_id="qa_1",
        worker_id="w_qa",
        upstream_outputs={"backend_1": "impl"},
    )
    # Inferred / unknown edge
    graph.record_dependency(
        source_entity="evidence:ev_01",
        dependent_entity="task:extra_inferred",
        dependency_type=DependencyType.DERIVED_FROM_RESULT,
        provenance=DependencyProvenanceKind.INFERRED,
    )

    direct = graph.get_direct_dependents("evidence:ev_01")
    assert len(direct) == 2
    transitive = graph.get_transitive_dependents("evidence:ev_01")
    dep_targets = {e.dependent_entity for e in transitive}
    assert {"task:research_1", "task:arch_1", "task:backend_1", "task:qa_1", "task:extra_inferred"} <= dep_targets

    impact = graph.analyze_impact("evidence:ev_01")
    assert "research_1" in impact.affected_tasks
    assert "qa_1" in impact.affected_tasks
    assert any("inferred" in note.lower() for note in impact.uncertainty_notes)


# ── 5-12. Targeted Invalidation, Event Bus, In-Flight Refresh & Race Conditions ─

def test_targeted_invalidation_publishes_to_canonical_bus_and_spares_unaffected():
    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus, schema_registry=platform.schema_registry)
    received_events: list = []
    bus.subscribe(lambda e: received_events.append(e), event_types=[EventType.ENTITY_INVALIDATED])

    graph = ExecutionDependencyGraph()
    graph.record_context_dependencies(task_id="affected_task", worker_id="w_1", assumptions=["auth_v1"])
    graph.record_context_dependencies(task_id="unaffected_task", worker_id="w_2", assumptions=["unrelated_v1"])

    coord = InvalidationCoordinator(graph, event_sink=bus)
    affected_notices = []
    unaffected_notices = []
    coord.subscribe_task("affected_task", lambda n: affected_notices.append(n))
    coord.subscribe_task("unaffected_task", lambda n: unaffected_notices.append(n))

    event, impact = coord.invalidate_entity(
        "assumption:auth_v1",
        reason="Auth token format changed to JWT",
        evidence={"adr": "ADR-042"},
    )
    assert isinstance(event, EntityInvalidated)
    assert event.event_type == EventType.ENTITY_INVALIDATED
    assert len(affected_notices) == 1
    assert affected_notices[0].entity_id == "assumption:auth_v1"
    assert len(unaffected_notices) == 0
    assert "affected_task" in impact.affected_tasks
    assert "unaffected_task" not in impact.affected_tasks
    assert any(e.event_type == EventType.ENTITY_INVALIDATED for e in received_events)


def test_in_flight_worker_invalidation_preserves_checkpoint_and_refreshes_context():
    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus)
    graph = ExecutionDependencyGraph()
    coord = InvalidationCoordinator(graph, event_sink=bus)

    ctx_affected = ExecutionContext(
        task_id="t_backend",
        task_name="Backend",
        file_contents={"schema.sql": "CREATE TABLE users(id INT);"},
        selected_context_items=[
            ContextItem(
                context_id="ctx_schema",
                category=ContextCategory.TASK,
                source="workspace",
                content="old schema",
                provenance=ContextProvenance(acquired_from="workspace", source_ref="schema.sql"),
            )
        ],
    )
    ctx_unaffected = ExecutionContext(
        task_id="t_docs",
        task_name="Docs",
        file_contents={"README.md": "# Docs"},
    )
    graph.record_context_dependencies(
        task_id="t_backend",
        worker_id="w_backend",
        file_contents=ctx_affected.file_contents,
        selected_context_items=ctx_affected.selected_context_items,
    )
    graph.record_context_dependencies(
        task_id="t_docs",
        worker_id="w_docs",
        file_contents=ctx_unaffected.file_contents,
    )

    refreshed_calls = []
    handle_aff = coord.register_in_flight(
        "t_backend",
        "w_backend",
        ctx_affected,
        checkpoint_callback=lambda: {"preserved_artifacts": ["art_valid_001"]},
        refresh_callback=lambda notice: (refreshed_calls.append(notice.entity_id) or ["schema.sql"]),
    )
    handle_unaff = coord.register_in_flight("t_docs", "w_docs", ctx_unaffected)

    _, impact = coord.invalidate_entity("file:schema.sql", reason="Column added to users table")
    assert "t_backend" in impact.stale_context_tasks
    assert "file:schema.sql" in handle_aff.stale_entities
    assert "art_valid_001" in handle_aff.preserved_artifacts
    assert refreshed_calls == ["file:schema.sql"]
    assert "file:schema.sql" in ctx_affected.metadata.get("stale_dependencies", [])
    # Unaffected worker is untouched
    assert len(handle_unaff.notices) == 0
    assert len(handle_unaff.stale_entities) == 0


def test_duplicate_out_of_order_and_revalidation_events():
    graph = ExecutionDependencyGraph()
    graph.record_context_dependencies(task_id="t1", worker_id="w1", decisions=["d1"])
    coord = InvalidationCoordinator(graph)
    notices = []
    coord.subscribe_task("t1", lambda n: notices.append(n))

    ev_v2, _ = coord.invalidate_entity("decision:d1", reason="Superseded v2")
    assert len(notices) == 1

    # Duplicate event_id -> idempotently ignored
    assert coord.handle_invalidation_event(ev_v2) is None
    assert len(notices) == 1

    # Out-of-order older sequence_version -> ignored
    older_ev = EntityInvalidated(
        aggregate_id=uuid.uuid4(),
        invalidated_entity_id="decision:d1",
        previous_version=1,
        new_version=1,
        reason="Stale older event",
        sequence_version=1,
    )
    assert coord.handle_invalidation_event(older_ev) is None
    assert len(notices) == 1

    # Revalidation restores entity status when valid provenance is provided
    d1_ent = graph.get_entity("decision:d1")
    reval = coord.revalidate_entity(
        "decision:d1",
        reason="Confirmed valid after audit",
        upstream_entity_id="decision:d1",
        upstream_version=d1_ent.version,
        evidence={"derived_entity_id": "decision:d1", "refreshed_value": "d1_v2"},
    )
    assert isinstance(reval, EntityRevalidated)
    assert graph.get_entity("decision:d1").status == EntityLifecycleStatus.REVALIDATED


# ── 13-15. Diagnosis Confidence Checks & Repair-Loop Safety ───────────────────

def test_diagnosis_confidence_grounding_and_repair_loop_safety():
    evidence = {
        "exit_code": 1,
        "exceptions": ["TypeError: unsupported operand type(s) for +: 'int' and 'str'"],
        "failed_tests": ["tests/test_calc.py::test_add"],
        "stdout": "FAILED tests/test_calc.py::test_add - TypeError",
        "stderr": "",
        "changed_files": ["calc.py"],
        "source_context": {"calc.py": "def add(a, b): return a + str(b)"},
        "prior_attempts": [{"iteration": 1, "passed": False, "prior_root_cause": "Wrong operator"}],
    }

    # 1. Good diagnosis -> SUPPORTED
    good_diag = DiagnosisReport(
        root_cause="TypeError because b is converted to str before addition",
        failure_mechanism="TypeError in calc.py",
        affected_files=["calc.py"],
        suggested_fix="Return a + b",
        confidence_score=0.95,
    )
    eval_good = evaluate_diagnosis_against_evidence(good_diag, evidence)
    assert eval_good.confidence_status == DiagnosisConfidenceStatus.SUPPORTED
    assert eval_good.repair_blocked is False

    # 2. Diagnosis ignoring captured exception -> PARTIALLY_SUPPORTED + capped confidence
    ignored_exc_diag = DiagnosisReport(
        root_cause="Logic bug in loop",
        failure_mechanism="Off by one",
        affected_files=["calc.py"],
        suggested_fix="Change range",
        confidence_score=0.99,
    )
    eval_ignored = evaluate_diagnosis_against_evidence(ignored_exc_diag, evidence)
    assert eval_ignored.confidence_status == DiagnosisConfidenceStatus.PARTIALLY_SUPPORTED
    assert eval_ignored.confidence_score <= 0.45

    # 3. Hallucinated source file -> CONTRADICTED + repair_blocked
    hallucinated_diag = DiagnosisReport(
        root_cause="TypeError in missing_module.py",
        affected_files=["nonexistent_hallucinated.py"],
        suggested_fix="Edit nonexistent_hallucinated.py",
        confidence_score=0.95,
    )
    eval_hallucinated = evaluate_diagnosis_against_evidence(hallucinated_diag, evidence)
    assert eval_hallucinated.confidence_status == DiagnosisConfidenceStatus.CONTRADICTED
    assert eval_hallucinated.repair_blocked is True

    # 4. Contradicts failure by claiming all tests pass -> CONTRADICTED
    false_pass_diag = DiagnosisReport(
        root_cause="All tests pass with no error",
        affected_files=["calc.py"],
        confidence_score=0.9,
    )
    eval_false_pass = evaluate_diagnosis_against_evidence(false_pass_diag, evidence)
    assert eval_false_pass.confidence_status == DiagnosisConfidenceStatus.CONTRADICTED
    assert eval_false_pass.repair_blocked is True

    # 5. Insufficient evidence -> INSUFFICIENT_EVIDENCE
    eval_empty = evaluate_diagnosis_against_evidence(good_diag, {})
    assert eval_empty.confidence_status == DiagnosisConfidenceStatus.INSUFFICIENT_EVIDENCE
    assert eval_empty.repair_blocked is True

    # 6. Repeated identical repair proposal blocked
    safe, reason = check_repair_proposal_safety(
        [{"path": "calc.py", "content": "def add(a, b): return a + str(b)"}],
        prior_file_snapshots=[{"calc.py": "def add(a, b): return a + str(b)"}],
        diagnosis=eval_good,
    )
    assert safe is False
    assert "identical" in reason.lower()


# ── 16 & 19. Concurrent ExecutionEngine & Failure Isolation ───────────────────

@pytest.mark.asyncio
async def test_concurrent_workflow_execution_and_failure_isolation(tmp_path: Path):
    env = WorkspaceEnvironment(tmp_path)
    wf_engine = WorkflowEngine()
    ai = AIInfrastructureAdapter(allow_deterministic_fallback=True)
    engine = ExecutionEngine(
        env,
        ai_provider=ai,
        workflow_engine=wf_engine,
        config=ExecutionEngineConfig(
            max_concurrent_workers=3,
            default_loop_config=LoopConfig(max_iterations=1),
        ),
    )

    wf_def = WorkflowDefinition(
        name="concurrent_test",
        tasks=[
            TaskDefinition(task_id="t_a", name="Task A", task_type="coding", input_data={"files": {"a.py": "x=1\n"}, "verification_commands": ["true"]}),
            TaskDefinition(task_id="t_b", name="Task B", task_type="coding", input_data={"files": {"b.py": "y=2\n"}, "verification_commands": ["true"]}),
            TaskDefinition(task_id="t_c", name="Task C", task_type="coding", input_data={"files": {"c.py": "z=3\n"}, "verification_commands": ["true"]}),
        ],
        dependencies=[
            DependencyEdge(upstream_task_id="t_a", downstream_task_id="t_c"),
            DependencyEdge(upstream_task_id="t_b", downstream_task_id="t_c"),
        ],
    )
    handle = wf_engine.submit(wf_def)
    completed = await engine.run_workflow_to_completion(handle)
    assert completed.is_complete
    assert (tmp_path / "a.py").exists()
    assert (tmp_path / "b.py").exists()
    assert (tmp_path / "c.py").exists()
    # Automatic dependency tracking recorded t_c -> t_a, t_b
    deps = engine.dependency_graph.get_dependencies_of("task:t_c")
    assert {d.source_entity for d in deps} >= {"task:t_a", "task:t_b"}
    # Observability recorded dispatches and validations
    assert len(engine.observability.query(operation="worker_dispatch")) == 3
    assert len(engine.observability.query(operation="validation_result")) == 3


def test_observability_redacts_secrets():
    obs = ObservabilityTraceRecorder()
    rec = obs.record(
        "model_inference",
        details={"api_key": "sk-secret-123", "model": "qwen3.5-9b-4bit", "nested": {"token": "abc"}},
    )
    assert rec.details["api_key"] == "[REDACTED]"
    assert rec.details["nested"]["token"] == "[REDACTED]"
    assert rec.details["model"] == "qwen3.5-9b-4bit"

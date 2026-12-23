#!/usr/bin/env python3
"""
AutoForge Step 4: Reproducible Invalidation & Confidence POC.

Exercises the actual integrated AutoForge system:
- EventPlatform + CanonicalEventBus
- build_ai_infrastructure (ModelCapacityManager max_concurrency=2, LocalRuntimeProviderAdapter -> KAT 18B)
- build_execution_engine (ExecutionDependencyGraph, InvalidationCoordinator, WorkforceDispatcher)
- All 23 logical worker profiles in WORKER_REGISTRY
- FailureDiagnoser + evaluate_diagnosis_against_evidence + check_repair_proposal_safety + EngineeringLoop
"""

from __future__ import annotations

import asyncio
import csv
import json
import sys
import tempfile
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from autoforge_ai_infrastructure.execution import RoutedModelExecutor
from autoforge_composition.ai_infrastructure_wiring import build_ai_infrastructure
from autoforge_composition.execution_wiring import build_execution_engine
from autoforge_event_platform import EventPlatform
from autoforge_event_platform.adapter import CanonicalEventBus
from autoforge_events.event_types import EventType
from autoforge_execution.ai_adapter import AIInfrastructureAdapter
from autoforge_execution.context import ExecutionContext
from autoforge_execution.diagnosis import (
    FailureDiagnoser,
    check_repair_proposal_safety,
    evaluate_diagnosis_against_evidence,
)
from autoforge_execution.evaluation import EvaluationEngine
from autoforge_execution.loop import EngineeringLoop
from autoforge_execution.models import (
    CommandSpec,
    DiagnosisReport,
    LoopConfig,
)
from autoforge_workforce.registry import WORKER_REGISTRY
import autoforge_workforce.workers  # noqa: F401 - registers all 23 workers
from autoforge_workflows.models import TaskDefinition

MLX_BASE_URL = "http://127.0.0.1:19801/v1"
EXPECTED_MODEL = "mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B"
OUT_DIR = Path(__file__).resolve().parent


def probe_mlx_server() -> dict[str, Any]:
    with urllib.request.urlopen(f"{MLX_BASE_URL}/models", timeout=3.0) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    models = [m.get("id") for m in (payload.get("data") or []) if isinstance(m, dict)]
    return {
        "base_url": MLX_BASE_URL,
        "healthy": True,
        "models_count": len(models),
        "expected_model_present": EXPECTED_MODEL in models,
        "primary_model": models[0] if models else None,
        "models": models,
    }


def build_23_worker_tasks() -> tuple[list[TaskDefinition], list[TaskDefinition], set[str], set[str]]:
    """Build 23 distinct tasks covering all 23 logical worker profiles.

    Returns (batch_a_tasks, batch_b_inflight_tasks, affected_task_ids, unaffected_task_ids).
    8 tasks depend on `assumption:auth_protocol_v1` (6 direct + 2 transitive).
    15 tasks depend on `assumption:logging_format_v1` & `config:metrics_interval_60s` (unaffected).
    """
    profiles = WORKER_REGISTRY.list_workers()
    assert len(profiles) == 23, f"Expected 23 worker profiles, got {len(profiles)}"

    direct_affected_profiles = {
        "architecture_engineer",
        "backend_engineer",
        "security_engineer",
        "frontend_engineer",
        "qa_engineer",
        "legacy_integration_engineer",
    }
    transitive_upstream_map = {
        "migration_engineer": ("backend_engineer", "backend_contract_v1"),
        "dependency_impact_analyst": ("backend_engineer", "backend_contract_v1"),
    }

    batch_b_profiles = [
        "security_engineer",       # affected
        "frontend_engineer",       # affected
        "documentation_engineer",  # unaffected
        "ui_designer",             # unaffected
    ]
    batch_a_profiles = [p for p in profiles if p not in batch_b_profiles]
    ordered_profiles = batch_a_profiles + batch_b_profiles

    profile_to_tid: dict[str, str] = {
        prof: f"task_{idx:02d}_{prof}"
        for idx, prof in enumerate(ordered_profiles, start=1)
    }

    tasks_by_prof: dict[str, TaskDefinition] = {}
    affected_task_ids: set[str] = set()
    unaffected_task_ids: set[str] = set()

    for prof in ordered_profiles:
        tid = profile_to_tid[prof]
        if prof in direct_affected_profiles:
            input_data: dict[str, Any] = {
                "assumptions": ["auth_protocol_v1"],
                "configs": ["auth_ttl_3600"],
                "verification_commands": [["python3", "-c", f"print('{tid}_ok')"]],
            }
            affected_task_ids.add(tid)
        elif prof in transitive_upstream_map:
            up_prof, up_val = transitive_upstream_map[prof]
            up_tid = profile_to_tid[up_prof]
            input_data = {
                "upstream_outputs": {up_tid: up_val},
                "assumptions": ["migration_wave_1"],
                "verification_commands": [["python3", "-c", f"print('{tid}_ok')"]],
            }
            affected_task_ids.add(tid)
        else:
            input_data = {
                "assumptions": ["logging_format_v1"],
                "configs": ["metrics_interval_60s"],
                "verification_commands": [["python3", "-c", f"print('{tid}_ok')"]],
            }
            unaffected_task_ids.add(tid)

        tasks_by_prof[prof] = TaskDefinition(
            task_id=tid,
            name=f"POC {prof}",
            description=f"Create a minimal Python stub for {prof}. Keep output very brief.",
            task_type=prof,
            input_data=input_data,
        )

    batch_a = [tasks_by_prof[p] for p in batch_a_profiles]
    batch_b = [tasks_by_prof[p] for p in batch_b_profiles]
    return batch_a, batch_b, affected_task_ids, unaffected_task_ids


async def run_confidence_and_diagnosis_cases(
    engine: Any,
    ai_adapter: AIInfrastructureAdapter,
    workspace_root: Path,
) -> dict[str, Any]:
    """Phase 4: Exercise real evidence-grounded diagnosis & repair safety checks."""
    diagnoser = FailureDiagnoser(ai_adapter)

    (workspace_root / "calc.py").write_text(
        "def divide(a: int, b: int) -> float:\n    return a / b\n",
        encoding="utf-8",
    )
    (workspace_root / "test_calc.py").write_text(
        "from calc import divide\n\ndef test_divide_by_zero():\n    assert divide(10, 0) == 0\n",
        encoding="utf-8",
    )

    cmd_res = await engine._env.execute_command(
        CommandSpec(argv=[sys.executable, "-m", "pytest", "test_calc.py", "-q"])
    )
    eval_res = EvaluationEngine().evaluate_attempt([cmd_res])

    ctx = ExecutionContext(
        task_id="diag_poc_task",
        workflow_id=uuid.uuid4(),
        workspace_root=workspace_root,
        task_name="Fix divide by zero",
        task_description="Fix divide(10, 0) failure in calc.py",
        task_type="backend_engineer",
        project_files=["calc.py", "test_calc.py"],
        file_contents={
            "calc.py": (workspace_root / "calc.py").read_text(encoding="utf-8"),
            "test_calc.py": (workspace_root / "test_calc.py").read_text(encoding="utf-8"),
        },
    )

    t0 = time.perf_counter()
    kat_diag = await diagnoser.diagnose(ctx, eval_res, [cmd_res])
    kat_diag_ms = round((time.perf_counter() - t0) * 1000, 2)

    captured_evidence = {
        "status": eval_res.status.value,
        "exit_code": cmd_res.exit_code,
        "failures": eval_res.failures,
        "failed_tests": ["test_calc.py::test_divide_by_zero"],
        "exceptions": ["ZeroDivisionError: division by zero"],
        "stdout": cmd_res.stdout,
        "stderr": cmd_res.stderr,
        "changed_files": ["calc.py", "test_calc.py"],
        "source_context": ctx.file_contents,
    }

    # Case 1: SUPPORTED
    supported_input = DiagnosisReport(
        root_cause="ZeroDivisionError in calc.py divide() when b == 0",
        failure_mechanism="divide(10, 0) raises ZeroDivisionError because b is not guarded.",
        affected_files=["calc.py"],
        suggested_fix="Return 0.0 when b == 0 in calc.py",
        confidence_score=0.9,
    )
    supported_eval = evaluate_diagnosis_against_evidence(supported_input, captured_evidence)
    supported_safe, supported_safe_reason = check_repair_proposal_safety(
        [{"path": "calc.py", "content": "def divide(a: int, b: int) -> float:\n    return 0.0 if b == 0 else a / b\n"}],
        prior_file_snapshots=[],
        diagnosis=supported_eval,
    )

    # Case 2: CONTRADICTED (claims all tests pass + references hallucinated file)
    contradicted_input = DiagnosisReport(
        root_cause="All tests pass with no error",
        failure_mechanism="Succeeded without any failure in nonexistent_ghost_module.py",
        affected_files=["nonexistent_ghost_module.py"],
        suggested_fix="No changes needed",
        confidence_score=0.95,
    )
    contradicted_eval = evaluate_diagnosis_against_evidence(contradicted_input, captured_evidence)
    contradicted_safe, contradicted_safe_reason = check_repair_proposal_safety(
        [{"path": "calc.py", "content": "def divide(a, b): return a / b"}],
        prior_file_snapshots=[],
        diagnosis=contradicted_eval,
    )

    # Case 3: INSUFFICIENT_EVIDENCE (empty evidence)
    insufficient_input = DiagnosisReport(
        root_cause="Unknown failure",
        failure_mechanism="Assumed syntax issue",
        affected_files=["calc.py"],
        suggested_fix="Rewrite calc.py",
        confidence_score=0.85,
    )
    insufficient_eval = evaluate_diagnosis_against_evidence(insufficient_input, {})
    insufficient_safe, insufficient_safe_reason = check_repair_proposal_safety(
        [{"path": "calc.py", "content": "def divide(a, b): return 0"}],
        prior_file_snapshots=[],
        diagnosis=insufficient_eval,
    )

    # Case 4: REPEATED FAILURE (repeats prior failed root cause + identical edit)
    repeated_evidence = {
        **captured_evidence,
        "prior_attempts": [
            {
                "iteration": 1,
                "passed": False,
                "changed_files": ["calc.py"],
                "prior_root_cause": "ZeroDivisionError in calc.py divide() when b == 0",
            }
        ],
    }
    repeated_eval = evaluate_diagnosis_against_evidence(supported_input, repeated_evidence)
    prior_snapshot = {"calc.py": "def divide(a: int, b: int) -> float:\n    return a / b\n"}
    repeated_safe, repeated_safe_reason = check_repair_proposal_safety(
        [{"path": "calc.py", "content": prior_snapshot["calc.py"]}],
        prior_file_snapshots=[prior_snapshot],
        diagnosis=repeated_eval,
    )

    # Verify EngineeringLoop blocks repair when diagnosis.repair_blocked is True
    # and permits repair when diagnosis.repair_blocked is False
    class _LoopProbeAI:
        def __init__(self, diag: DiagnosisReport) -> None:
            self._diag = diag
            self.repair_called = False
        async def generate_plan(self, context: ExecutionContext) -> str:
            return "probe plan"
        async def generate_implementation(self, context: ExecutionContext, plan: str) -> list[dict[str, Any]]:
            return []
        async def diagnose_failure(self, context: ExecutionContext, failure_evidence: dict[str, Any]) -> DiagnosisReport:
            return self._diag
        async def generate_repair(self, context: ExecutionContext, diagnosis: DiagnosisReport) -> list[dict[str, Any]]:
            self.repair_called = True
            return [{"path": "calc.py", "content": "def divide(a: int, b: int) -> float:\n    return 0.0 if b == 0 else a / b\n"}]

    async def _probe_loop(diag: DiagnosisReport) -> bool:
        ai = _LoopProbeAI(diag)
        loop = EngineeringLoop(
            environment=engine._env,
            ai_provider=ai,
            artifact_pipeline=engine._artifacts,
            governance=engine._governance,
            config=LoopConfig(max_iterations=2, max_consecutive_failures=2, stop_on_first_pass=True),
        )
        loop_ctx = ExecutionContext(
            task_id=f"loop_probe_{diag.confidence_status.value}",
            workflow_id=uuid.uuid4(),
            workspace_root=workspace_root,
            task_name="Loop Probe",
            task_description="Probe EngineeringLoop repair gating",
            task_type="backend_engineer",
            project_files=["calc.py", "test_calc.py"],
            input_data={"verification_commands": [[sys.executable, "-m", "pytest", "test_calc.py", "-q"]]},
        )
        await loop.run(loop_ctx, "probe_worker")
        return ai.repair_called

    supported_loop_repair_called = await _probe_loop(supported_eval)
    contradicted_loop_repair_called = await _probe_loop(contradicted_eval)
    insufficient_loop_repair_called = await _probe_loop(insufficient_eval)

    # Restore calc.py after supported loop probe
    (workspace_root / "calc.py").write_text(
        "def divide(a: int, b: int) -> float:\n    return a / b\n",
        encoding="utf-8",
    )

    def _serialize_case(
        name: str,
        orig: DiagnosisReport,
        evaluated: DiagnosisReport,
        ev: dict[str, Any],
        safe: bool,
        safe_reason: str,
        loop_permitted: bool | None,
    ) -> dict[str, Any]:
        return {
            "case": name,
            "original_diagnosis": orig.model_dump(mode="json"),
            "captured_evidence_summary": {
                "exit_code": ev.get("exit_code"),
                "failed_tests": ev.get("failed_tests", []),
                "exceptions": ev.get("exceptions", []),
                "changed_files": ev.get("changed_files", []),
                "prior_attempts_count": len(ev.get("prior_attempts", [])),
            },
            "confidence_status": evaluated.confidence_status.value,
            "confidence_score": evaluated.confidence_score,
            "confidence_reasons": evaluated.confidence_reasons,
            "evidence_references": evaluated.evidence_references,
            "repair_blocked": evaluated.repair_blocked,
            "check_repair_proposal_safety_passed": safe,
            "check_repair_proposal_safety_reason": safe_reason,
            "engineering_loop_permitted_repair": loop_permitted,
        }

    return {
        "kat18b_live_diagnosis": {
            "latency_ms": kat_diag_ms,
            "confidence_status": kat_diag.confidence_status.value,
            "confidence_score": kat_diag.confidence_score,
            "confidence_reasons": kat_diag.confidence_reasons,
            "evidence_references": kat_diag.evidence_references,
            "repair_blocked": kat_diag.repair_blocked,
            "root_cause": kat_diag.root_cause,
            "affected_files": kat_diag.affected_files,
        },
        "cases": [
            _serialize_case(
                "SUPPORTED", supported_input, supported_eval, captured_evidence,
                supported_safe, supported_safe_reason, supported_loop_repair_called,
            ),
            _serialize_case(
                "CONTRADICTED", contradicted_input, contradicted_eval, captured_evidence,
                contradicted_safe, contradicted_safe_reason, contradicted_loop_repair_called,
            ),
            _serialize_case(
                "INSUFFICIENT_EVIDENCE", insufficient_input, insufficient_eval, {},
                insufficient_safe, insufficient_safe_reason, insufficient_loop_repair_called,
            ),
            _serialize_case(
                "REPEATED_FAILURE", supported_input, repeated_eval, repeated_evidence,
                repeated_safe, repeated_safe_reason, None,
            ),
        ],
    }


async def execute_single_run(run_index: int) -> dict[str, Any]:
    run_id = f"run_{run_index}_{uuid.uuid4().hex[:8]}"
    run_t0 = time.perf_counter()

    platform = EventPlatform()
    bus = CanonicalEventBus(platform.event_bus, schema_registry=platform.schema_registry)
    emitted_events: list[dict[str, Any]] = []
    bus.subscribe(
        lambda e: emitted_events.append({
            "event_type": e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type),
            "event_id": str(e.event_id),
            "entity_id": getattr(e, "invalidated_entity_id", getattr(e, "entity_id", None)),
            "task_id": getattr(e, "task_id", None),
        }),
        event_types=[EventType.ENTITY_INVALIDATED, EventType.CONTEXT_REFRESHED],
    )

    ai_infra = build_ai_infrastructure(
        include_workforce_models=True,
        bind_adapters=True,
        local_runtime_base_url=MLX_BASE_URL,
    )
    routed_exec = RoutedModelExecutor(router=ai_infra.router, executors=ai_infra.executor_registry)

    with tempfile.TemporaryDirectory(prefix=f"autoforge_step4_r{run_index}_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        engine = build_execution_engine(
            workspace_root=tmp_path,
            canonical_bus=bus,
            model_router=ai_infra.router,
            model_executor=routed_exec,
            capacity_router=ai_infra.capacity_router,
            max_concurrent_workers=4,
        )
        engine._dispatcher._loop_config = LoopConfig(max_iterations=1, stop_on_first_pass=True)

        wf_id = uuid.uuid4()
        batch_a, batch_b, affected_ids, unaffected_ids = build_23_worker_tasks()
        coord = engine.invalidation_coordinator
        graph = engine.dependency_graph

        # Subscribe to notices for all 23 tasks
        subscriber_notices: dict[str, list[dict[str, Any]]] = {
            t.task_id: [] for t in (batch_a + batch_b)
        }
        for t in (batch_a + batch_b):
            def _make_cb(tid: str):
                return lambda n: subscriber_notices[tid].append({
                    "entity_id": n.entity_id,
                    "reason": n.reason,
                    "previous_version": n.previous_version,
                    "new_version": n.new_version,
                    "recommended_action": n.recommended_action,
                })
            coord.subscribe_task(t.task_id, _make_cb(t.task_id))

        sem = asyncio.Semaphore(4)

        async def _run_one_task(tdef: TaskDefinition) -> dict[str, Any]:
            async with sem:
                t_start = time.perf_counter()
                try:
                    passed, arts, eval_res, worker = await engine._dispatcher.dispatch_task(
                        tdef, workflow_id=wf_id
                    )
                    dt_s = round(time.perf_counter() - t_start, 3)
                    return {
                        "run_id": run_id,
                        "task_id": tdef.task_id,
                        "worker_type": tdef.task_type,
                        "worker_id": worker.worker_id,
                        "expected_affected": tdef.task_id in affected_ids,
                        "passed": passed,
                        "artifacts_count": len(arts),
                        "duration_s": dt_s,
                        "error": None,
                    }
                except Exception as exc:
                    dt_s = round(time.perf_counter() - t_start, 3)
                    return {
                        "run_id": run_id,
                        "task_id": tdef.task_id,
                        "worker_type": tdef.task_type,
                        "worker_id": "error",
                        "expected_affected": tdef.task_id in affected_ids,
                        "passed": False,
                        "artifacts_count": 0,
                        "duration_s": dt_s,
                        "error": str(exc),
                    }

        # 1. Execute Batch A (19 workers, bounded to 4 concurrent dispatchers, max 2 concurrent MLX calls)
        batch_a_results = await asyncio.gather(*[_run_one_task(t) for t in batch_a])

        # 2. Launch Batch B (4 workers: 2 affected, 2 unaffected) concurrently
        batch_b_coros = [asyncio.create_task(_run_one_task(t)) for t in batch_b]

        # Wait until all 4 Batch B tasks are actively registered in-flight
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            handles = {t.task_id: coord.get_in_flight_handle(t.task_id) for t in batch_b}
            if all(h is not None for h in handles.values()):
                break
            await asyncio.sleep(0.05)

        handles = {t.task_id: coord.get_in_flight_handle(t.task_id) for t in batch_b}
        in_flight_before_invalidation = [tid for tid, h in handles.items() if h is not None]

        # Phase 3A/B/C: Controlled invalidation of assumption:auth_protocol_v1 while Batch B is in-flight
        ev1, impact1 = coord.invalidate_entity(
            "assumption:auth_protocol_v1",
            reason="OAuth2 token signing rotated to EdDSA v2",
            evidence={"source": "security_advisory_004"},
            originating_workflow_id=wf_id,
        )

        # Capture in-flight handle states immediately after invalidation
        handle_states_after_invalidation: dict[str, Any] = {}
        for t in batch_b:
            h = coord.get_in_flight_handle(t.task_id)
            if h is not None:
                handle_states_after_invalidation[t.task_id] = {
                    "notices_count": len(h.notices),
                    "stale_entities": sorted(h.stale_entities),
                    "context_stale_dependencies": list(h.context.metadata.get("stale_dependencies", [])),
                    "interrupted": h.interrupted,
                }

        # Phase 3D: Duplicate invalidation event (same event_id)
        dup_impact = coord.handle_invalidation_event(ev1)

        # Phase 3E: Stale / out-of-order invalidation event (sequence_version=0 < last_seq)
        stale_ev = ev1.model_copy(update={"event_id": uuid.uuid4(), "sequence_version": 0})
        stale_impact = coord.handle_invalidation_event(stale_ev)

        # Wait for Batch B to finish
        batch_b_results = await asyncio.gather(*batch_b_coros)
        all_worker_results = batch_a_results + batch_b_results

        # Phase 3F: Verify all in-flight handles cleaned up
        remaining_in_flight = [
            t.task_id for t in (batch_a + batch_b)
            if coord.get_in_flight_handle(t.task_id) is not None
        ]

        # Enrich worker results with notice counts
        for rec in all_worker_results:
            tid = rec["task_id"]
            rec["notices_delivered"] = len(subscriber_notices[tid])
            rec["identified_by_impact_graph"] = tid in impact1.affected_tasks

        # Phase 4: Confidence & Diagnosis Experiment
        ai_adapter = engine._dispatcher._ai
        phase4_results = await run_confidence_and_diagnosis_cases(engine, ai_adapter, tmp_path)

        # Collect model inference timing stats from AIInfrastructureAdapter execution history
        exec_hist = getattr(ai_adapter, "_execution_history", [])
        latencies = [round(r.latency_ms, 2) for r in exec_hist if getattr(r, "latency_ms", None) is not None]
        models_used = sorted({r.model_id for r in exec_hist if getattr(r, "model_id", None)})
        providers_used = sorted({r.provider_id for r in exec_hist if getattr(r, "provider_id", None)})

        affected_notices_total = sum(len(subscriber_notices[tid]) for tid in affected_ids)
        unaffected_notices_total = sum(len(subscriber_notices[tid]) for tid in unaffected_ids)

        return {
            "run_id": run_id,
            "run_index": run_index,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "duration_s": round(time.perf_counter() - run_t0, 2),
            "runtime_config": {
                "authority_model": EXPECTED_MODEL,
                "mlx_base_url": MLX_BASE_URL,
                "capacity_manager_max_concurrency": ai_infra.capacity_manager._max_concurrency,
                "dispatcher_max_concurrent_workers": engine._dispatcher._max_concurrent,
                "models_routed": models_used,
                "providers_routed": providers_used,
                "inference_calls_count": len(exec_hist),
                "inference_latency_ms_min": min(latencies) if latencies else None,
                "inference_latency_ms_max": max(latencies) if latencies else None,
                "inference_latency_ms_avg": round(sum(latencies) / len(latencies), 2) if latencies else None,
            },
            "experiment_23_workers": {
                "total_logical_workers": len(all_worker_results),
                "affected_workers_expected": len(affected_ids),
                "unaffected_workers_expected": len(unaffected_ids),
                "affected_tasks_identified": sorted(impact1.affected_tasks),
                "direct_dependents": sorted(impact1.direct_dependents),
                "transitive_dependents": sorted(impact1.transitive_dependents),
                "affected_dependency_edges_count": len(impact1.affected_dependency_ids),
                "total_graph_edges": len(graph._edges),
                "total_notices_delivered": affected_notices_total + unaffected_notices_total,
                "affected_notices_delivered": affected_notices_total,
                "unaffected_notices_delivered": unaffected_notices_total,
                "in_flight_before_invalidation": in_flight_before_invalidation,
                "handle_states_after_invalidation": handle_states_after_invalidation,
                "remaining_in_flight_after_completion": remaining_in_flight,
                "all_handles_cleaned_up": len(remaining_in_flight) == 0,
            },
            "invalidation_propagation": {
                "primary_event": {
                    "event_id": str(ev1.event_id),
                    "entity_id": ev1.invalidated_entity_id,
                    "previous_version": ev1.previous_version,
                    "new_version": ev1.new_version,
                    "sequence_version": ev1.sequence_version,
                },
                "duplicate_event_ignored": dup_impact is None,
                "stale_event": {
                    "event_id": str(stale_ev.event_id),
                    "sequence_version": stale_ev.sequence_version,
                    "ignored": stale_impact is None,
                },
                "emitted_bus_events_count": len(emitted_events),
                "context_refreshed_events_count": sum(
                    1 for e in emitted_events if e["event_type"] == EventType.CONTEXT_REFRESHED.value
                ),
            },
            "confidence_and_diagnosis": phase4_results,
            "worker_records": all_worker_results,
        }


async def main() -> None:
    preflight = probe_mlx_server()
    print("Preflight MLX:", json.dumps(preflight, indent=2))
    assert preflight["expected_model_present"], "KAT 18B model not found on MLX server"

    runs: list[dict[str, Any]] = []
    all_worker_rows: list[dict[str, Any]] = []

    for idx in (1, 2, 3):
        print(f"=== Starting Run {idx}/3 ===")
        res = await execute_single_run(idx)
        runs.append(res)
        all_worker_rows.extend(res["worker_records"])
        print(
            f"Run {idx} done in {res['duration_s']}s | "
            f"affected_identified={len(res['experiment_23_workers']['affected_tasks_identified'])} | "
            f"unaffected_notices={res['experiment_23_workers']['unaffected_notices_delivered']} | "
            f"cleanup={res['experiment_23_workers']['all_handles_cleaned_up']}"
        )

    summary = {
        "preflight": preflight,
        "runs": runs,
    }
    json_path = OUT_DIR / "results_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    csv_path = OUT_DIR / "worker_results.csv"
    fieldnames = [
        "run_id", "task_id", "worker_type", "worker_id",
        "expected_affected", "identified_by_impact_graph",
        "notices_delivered", "passed", "artifacts_count", "duration_s", "error",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in all_worker_rows:
            writer.writerow({k: row[k] for k in fieldnames})

    print(f"Saved {json_path} and {csv_path}")


if __name__ == "__main__":
    asyncio.run(main())

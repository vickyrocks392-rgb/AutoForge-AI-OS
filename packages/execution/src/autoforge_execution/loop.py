"""
Engineering Loop - bounded autonomous engineering execution loop.

Phase 18-E Enhancement:
  When a rag_engine is provided, the diagnose->repair->re-test cycle is
  routed through RepairCycle which enforces:
    - real RAG evidence (Phase 18-D local Qdrant)
    - safe file edits with target/hash verification
    - bounded retry (max_repair_attempts)
    - deterministic re-evaluation before claiming PASS
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Protocol, runtime_checkable

from autoforge_connectors.filesystem import WorkspaceFilesystem
from autoforge_connectors.git import GitConnector

from autoforge_execution.ai_adapter import AIEngineeringProvider
from autoforge_execution.artifacts import ArtifactPipeline
from autoforge_execution.context import ExecutionContext
from autoforge_execution.diagnosis import FailureDiagnoser
from autoforge_execution.environment import WorkspaceEnvironment
from autoforge_execution.evaluation import EvaluationEngine
from autoforge_execution.governance import ExecutionGovernance
from autoforge_execution.models import (
    ArtifactProvenance,
    ArtifactRecord,
    ArtifactType,
    CommandResult,
    CommandSpec,
    DiagnosisReport,
    EvaluationResult,
    LoopConfig,
    LoopIterationRecord,
    LoopStatus,
    RAGRetrievalEngine,
)


logger = logging.getLogger(__name__)


class EngineeringLoop:
    """
    Executes a bounded, observable, recoverable autonomous engineering loop
    with optional Phase 18-E RAG-integrated repair cycle support.
    """

    def __init__(
        self,
        environment: WorkspaceEnvironment,
        ai_provider: AIEngineeringProvider,
        *,
        evaluation_engine: EvaluationEngine | None = None,
        diagnoser: FailureDiagnoser | None = None,
        artifact_pipeline: ArtifactPipeline | None = None,
        governance: ExecutionGovernance | None = None,
        config: LoopConfig | None = None,
        on_iteration_callback: Callable[[LoopIterationRecord], None] | None = None,
        rag_engine: RAGRetrievalEngine | None = None,
        invalidation_coordinator: Any | None = None,
    ) -> None:
        self._env = environment
        self._ai = ai_provider
        self._evaluator = evaluation_engine or EvaluationEngine()
        base_diagnoser = diagnoser or FailureDiagnoser(self._ai)
        self._artifacts = artifact_pipeline or ArtifactPipeline()
        self._governance = governance or ExecutionGovernance()
        self._config = config or LoopConfig()
        self._callback = on_iteration_callback
        self._invalidation_coordinator = invalidation_coordinator
        self._rag_engine: RAGRetrievalEngine | None = rag_engine
        if rag_engine is not None:
            try:
                from autoforge_execution_18e.diagnosis_rag import RAGIntegratedDiagnoser
                self._diagnoser: FailureDiagnoser = RAGIntegratedDiagnoser(
                    base_diagnoser, rag_engine=rag_engine
                )
            except Exception as exc:
                logger.warning("Failed to wire RAGIntegratedDiagnoser: %s", exc)
                self._diagnoser = base_diagnoser
        else:
            self._diagnoser = base_diagnoser
        self._status = LoopStatus.NOT_STARTED
        self._iterations: list[LoopIterationRecord] = []

    @property
    def status(self) -> LoopStatus:
        return self._status

    @property
    def iteration_history(self) -> list[LoopIterationRecord]:
        return list(self._iterations)

    def _check_and_reconcile_invalidation(
        self,
        context: ExecutionContext,
    ) -> tuple[bool, bool, str]:
        """Consume pending invalidation notices and safely reconcile context.

        Returns ``(had_invalidation, can_safely_continue, reason)``.
        """
        from autoforge_execution.invalidation import (
            TargetedInvalidationNotice,
            reconcile_invalidated_context,
        )

        coord = self._invalidation_coordinator
        notices: list[TargetedInvalidationNotice] = []
        if coord is not None and hasattr(coord, "consume_pending_notices"):
            notices = coord.consume_pending_notices(context.task_id)

        # Fallback: if stale_dependencies was marked without a coordinator reference
        if not notices:
            stale_deps = (getattr(context, "metadata", None) or {}).get("stale_dependencies") or []
            consumed_entities = {
                entry.get("entity_id")
                for entry in ((getattr(context, "metadata", None) or {}).get("consumed_invalidations") or [])
                if isinstance(entry, dict)
            }
            for ent_id in stale_deps:
                if ent_id not in consumed_entities:
                    notices.append(
                        TargetedInvalidationNotice(
                            entity_id=ent_id,
                            reason="Marked in context.metadata['stale_dependencies']",
                            previous_version=1,
                            new_version=None,
                            affected_parts=[ent_id],
                            evidence={},
                            recommended_action="reconsider",
                        )
                    )

        if not notices:
            return False, True, ""

        dep_graph = getattr(coord, "_graph", None) if coord is not None else None
        coord_lock = getattr(coord, "_lock", None) if coord is not None else None
        if coord_lock is not None:
            with coord_lock:
                reval = reconcile_invalidated_context(
                    context,
                    notices,
                    dependency_graph=dep_graph,
                    workspace_root=self._env.root,
                    invalidation_coordinator=coord,
                )
        else:
            reval = reconcile_invalidated_context(
                context,
                notices,
                dependency_graph=dep_graph,
                workspace_root=self._env.root,
                invalidation_coordinator=coord,
            )
        return True, reval.can_safely_continue, reval.reason

    async def run(
        self,
        context: ExecutionContext,
        worker_id: str,
        *,
        verification_commands: list[CommandSpec | list[str]] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[bool, list[ArtifactRecord], EvaluationResult | None]:
        self._status = LoopStatus.RUNNING
        start_time = time.perf_counter()
        produced_artifacts: list[ArtifactRecord] = []
        commands_to_run: list[Any] = list(verification_commands) if verification_commands else []
        if not commands_to_run:
            input_cmds = (
                context.input_data.get("verification_commands")
                or context.input_data.get("commands")
                or context.input_data.get("test_commands")
            )
            if isinstance(input_cmds, list):
                for cmd in input_cmds:
                    if isinstance(cmd, CommandSpec):
                        commands_to_run.append(cmd)
                    elif isinstance(cmd, list):
                        commands_to_run.append(CommandSpec(argv=cmd))
                    elif isinstance(cmd, str):
                        commands_to_run.append(CommandSpec(argv=cmd.split()))
        repair_cycle = None
        if self._rag_engine is not None:
            try:
                from autoforge_execution_18e.repair_cycle import RepairCycle, RepairCycleConfig
                repair_cfg = RepairCycleConfig(
                    max_repair_attempts=max(1, self._config.max_consecutive_failures),
                    stop_on_first_repair_success=True,
                    rag_enabled=True,
                    require_target_verification=True,
                    min_confidence_threshold=0.3,
                )
                repair_cycle = RepairCycle(
                    environment=self._env,
                    ai_provider=self._ai,
                    evaluation_engine=self._evaluator,
                    rag_engine=self._rag_engine,
                    file_editor=None,
                    config=repair_cfg,
                )
            except Exception as exc:
                logger.warning("Could not create RepairCycle: %s", exc)
                repair_cycle = None
        current_iteration = 0
        last_eval: EvaluationResult | None = None
        consecutive_failures = 0
        invalidation_replan_count = 0
        max_invalidation_replans = max(2, self._config.max_iterations)
        while current_iteration < self._config.max_iterations:
            current_iteration += 1
            elapsed = time.perf_counter() - start_time
            if elapsed > self._config.timeout_seconds:
                self._status = LoopStatus.TIMED_OUT
                break
            if is_cancelled and is_cancelled():
                self._status = LoopStatus.CANCELLED
                break

            # Safe checkpoint 1: before planning / generation
            had_inv, can_cont, inv_reason = self._check_and_reconcile_invalidation(context)
            if had_inv:
                if not can_cont:
                    from autoforge_execution.models import EvaluationStatus
                    last_eval = EvaluationResult(
                        status=EvaluationStatus.FAILED,
                        failures=[inv_reason],
                    )
                    context.last_evaluation = last_eval
                    self._status = LoopStatus.FAILED
                    return False, produced_artifacts, last_eval
                invalidation_replan_count += 1
                if invalidation_replan_count > max_invalidation_replans:
                    from autoforge_execution.models import EvaluationStatus
                    last_eval = EvaluationResult(
                        status=EvaluationStatus.FAILED,
                        failures=["Exceeded maximum invalidation re-plan attempts."],
                    )
                    context.last_evaluation = last_eval
                    self._status = LoopStatus.FAILED
                    return False, produced_artifacts, last_eval

            provenance = ArtifactProvenance(
                task_id=context.task_id,
                worker_id=worker_id,
                workflow_id=context.workflow_id,
                correlation_id=context.correlation_id,
                attempt_number=context.attempt_number,
                iteration=current_iteration,
            )

            if current_iteration == 1:
                try:
                    plan = await self._ai.generate_plan(context)
                    file_edits = await self._ai.generate_implementation(context, plan)
                except Exception as exc:
                    details = getattr(exc, "details", None) or {}
                    if isinstance(details, dict) and details.get("cancelled"):
                        had_inv_c, can_cont_c, inv_reason_c = self._check_and_reconcile_invalidation(context)
                        if had_inv_c:
                            if not can_cont_c:
                                from autoforge_execution.models import EvaluationStatus
                                last_eval = EvaluationResult(
                                    status=EvaluationStatus.FAILED,
                                    failures=[inv_reason_c],
                                )
                                context.last_evaluation = last_eval
                                self._status = LoopStatus.FAILED
                                return False, produced_artifacts, last_eval
                            invalidation_replan_count += 1
                            if invalidation_replan_count > max_invalidation_replans:
                                from autoforge_execution.models import EvaluationStatus
                                last_eval = EvaluationResult(
                                    status=EvaluationStatus.FAILED,
                                    failures=["Exceeded maximum invalidation re-plan attempts."],
                                )
                                context.last_evaluation = last_eval
                                self._status = LoopStatus.FAILED
                                return False, produced_artifacts, last_eval
                            if self._invalidation_coordinator is not None:
                                handle = self._invalidation_coordinator.get_in_flight_handle(context.task_id)
                                if handle is not None:
                                    handle.cancellation_token.reset()
                            current_iteration -= 1
                            continue
                    raise
                # Safe checkpoint 2: after LLM response, BEFORE writing/committing artifacts
                had_inv2, can_cont2, inv_reason2 = self._check_and_reconcile_invalidation(context)
                if had_inv2:
                    if not can_cont2:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=[inv_reason2],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    invalidation_replan_count += 1
                    if invalidation_replan_count > max_invalidation_replans:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=["Exceeded maximum invalidation re-plan attempts."],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    current_iteration -= 1
                    continue
            elif repair_cycle is not None:
                self._status = LoopStatus.REPAIRING
                last_eval_for_repair = context.last_evaluation
                if last_eval_for_repair is None:
                    from autoforge_execution.models import EvaluationStatus
                    last_eval_for_repair = EvaluationResult(
                        status=EvaluationStatus.FAILED,
                        failures=["previous iteration failed"],
                    )
                last_cmd_results = (
                    self._iterations[-1].commands_executed if self._iterations else []
                )
                repair_result = await repair_cycle.run(
                    context=context,
                    evaluation=last_eval_for_repair,
                    command_results=last_cmd_results,
                    verification_commands=commands_to_run,
                    on_attempt_callback=None,
                )
                # Safe checkpoint after repair_cycle, before recording evaluation/returning pass
                had_inv_rc, can_cont_rc, inv_reason_rc = self._check_and_reconcile_invalidation(context)
                if had_inv_rc:
                    if not can_cont_rc:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=[inv_reason_rc],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    invalidation_replan_count += 1
                    if invalidation_replan_count > max_invalidation_replans:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=["Exceeded maximum invalidation re-plan attempts."],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    current_iteration -= 1
                    continue
                plan = "Phase 18-E repair cycle"
                eval_res = repair_result.final_evaluation or last_eval_for_repair
                last_eval = eval_res
                context.last_evaluation = eval_res
                context.last_diagnosis = (
                    repair_result.attempts[-1].diagnosis
                    if repair_result.attempts else None
                )
                reeval_art = self._artifacts.record_evaluation_artifact(eval_res, provenance)
                produced_artifacts.append(reeval_art)
                changed_files: list[str] = []
                for attempt in repair_result.attempts:
                    for er in attempt.edit_results:
                        if er.success and er.edit:
                            changed_files.append(er.edit.target_path)
                iter_record = LoopIterationRecord(
                    iteration=current_iteration,
                    finished_at=None,
                    action_plan=plan,
                    changed_files=changed_files,
                    commands_executed=last_cmd_results,
                    evaluation=eval_res,
                    diagnosis=context.last_diagnosis,
                    passed=eval_res.passed if eval_res else False,
                )
                self._iterations.append(iter_record)
                context.prior_iterations.append(iter_record)
                if self._callback:
                    self._callback(iter_record)
                if not eval_res.passed:
                    consecutive_failures += 1
                else:
                    consecutive_failures = 0
                if eval_res.passed and self._config.stop_on_first_pass:
                    self._status = LoopStatus.COMPLETED
                    return True, produced_artifacts, eval_res
                if (consecutive_failures >= self._config.max_consecutive_failures
                    and current_iteration >= self._config.max_iterations):
                    break
                continue
            else:
                self._status = LoopStatus.REPAIRING
                diagnosis = context.last_diagnosis or DiagnosisReport(
                    root_cause="Previous attempt failed"
                )
                from autoforge_execution.diagnosis import check_repair_proposal_safety
                if diagnosis.repair_blocked:
                    logger.warning("Repair blocked by evidence-grounded diagnosis: %s", diagnosis.confidence_reasons)
                    self._status = LoopStatus.FAILED
                    break
                plan = "Repair plan based on root cause: " + diagnosis.root_cause
                file_edits = await self._ai.generate_repair(context, diagnosis)
                # Safe checkpoint after generate_repair, BEFORE writing files or recording artifacts
                had_inv_rep, can_cont_rep, inv_reason_rep = self._check_and_reconcile_invalidation(context)
                if had_inv_rep:
                    if not can_cont_rep:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=[inv_reason_rep],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    invalidation_replan_count += 1
                    if invalidation_replan_count > max_invalidation_replans:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=["Exceeded maximum invalidation re-plan attempts."],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    current_iteration -= 1
                    continue
                prior_snapshots = [
                    {f: context.file_contents.get(f, "") for f in rec.changed_files}
                    for rec in self._iterations
                    if rec.changed_files
                ]
                safe, safety_reason = check_repair_proposal_safety(
                    file_edits, prior_snapshots, diagnosis=diagnosis
                )
                if not safe:
                    logger.warning("Repair proposal blocked: %s", safety_reason)
                    self._status = LoopStatus.FAILED
                    break

            changed_files: list[str] = []
            for edit in file_edits:
                edit_path = edit.get("path")
                edit_content = edit.get("content", "")
                if edit_path:
                    self._env.filesystem.write_text(edit_path, edit_content, overwrite=True)
                    changed_files.append(edit_path)
                    if edit_path not in context.project_files:
                        context.project_files.append(edit_path)
                    context.file_contents[edit_path] = edit_content
                    # DEF-18L-01: register the ACTUAL generated source as a
                    # durable artifact, not just the file name.
                    #
                    # Before this, only a diff SUMMARY ("Modified files: ...")
                    # became durable, so a project's real deliverable existed
                    # only on the workspace filesystem and never reached the
                    # authoritative 18-K catalog. The final review therefore
                    # inspected platform bookkeeping instead of the project.
                    #
                    # This is the existing artifact boundary: the bytes flow
                    # through the same ArtifactPipeline -> DurableArtifactCatalog
                    # -> PhysicalArtifactStore -> COMMITTED path used by every
                    # other execution artifact. No second artifact store, no new
                    # persistence model, and no change to the 18-J/18-K state
                    # machine (the pipeline already honours idempotent replay).
                    source_art = self._artifacts.record_artifact(
                        name=edit_path,
                        artifact_type=ArtifactType.SOURCE_CODE,
                        content=edit_content,
                        provenance=provenance,
                        path=edit_path,
                    )
                    produced_artifacts.append(source_art)
            if changed_files:
                diff_summary = "Modified files: " + ", ".join(changed_files)
                diff_art = self._artifacts.record_diff_artifact(diff_summary, provenance)
                produced_artifacts.append(diff_art)
            cmd_results: list[CommandResult] = []
            for cmd_spec in commands_to_run:
                if is_cancelled and is_cancelled():
                    self._status = LoopStatus.CANCELLED
                    break
                if isinstance(cmd_spec, CommandSpec):
                    spec_to_run = cmd_spec
                    if "PYTHONDONTWRITEBYTECODE" not in cmd_spec.env:
                        spec_to_run = cmd_spec.model_copy(
                            update={"env": {**cmd_spec.env, "PYTHONDONTWRITEBYTECODE": "1"}}
                        )
                    cmd_res = await self._env.execute_command(spec_to_run)
                elif isinstance(cmd_spec, list):
                    cmd_res = await self._env.execute_command(
                        CommandSpec(argv=cmd_spec, env={"PYTHONDONTWRITEBYTECODE": "1"})
                    )
                else:
                    continue
                cmd_results.append(cmd_res)
                cmd_name = cmd_spec.argv[0] if isinstance(cmd_spec, CommandSpec) else cmd_spec[0]
                log_art = self._artifacts.record_artifact(
                    name="cmd_" + cmd_name + "_iter_" + str(current_iteration) + ".log",
                    artifact_type=ArtifactType.EXECUTION_LOG,
                    content="STDOUT:\n" + cmd_res.stdout + "\nSTDERR:\n" + cmd_res.stderr + "\nEXIT_CODE: " + str(cmd_res.exit_code),
                    provenance=provenance,
                )
                produced_artifacts.append(log_art)

            self._status = LoopStatus.EVALUATING
            eval_res = self._evaluator.evaluate_attempt(cmd_results)
            last_eval = eval_res
            context.last_evaluation = eval_res
            eval_art = self._artifacts.record_evaluation_artifact(eval_res, provenance)
            produced_artifacts.append(eval_art)
            diagnosis_report: DiagnosisReport | None = None
            if not eval_res.passed:
                consecutive_failures += 1
                diagnosis_report = await self._diagnoser.diagnose(context, eval_res, cmd_results)
                context.last_diagnosis = diagnosis_report
                diag_art = self._artifacts.record_diagnosis_artifact(diagnosis_report, provenance)
                produced_artifacts.append(diag_art)
            else:
                consecutive_failures = 0
            iter_record = LoopIterationRecord(
                iteration=current_iteration,
                finished_at=None,
                action_plan=plan,
                changed_files=changed_files,
                commands_executed=cmd_results,
                evaluation=eval_res,
                diagnosis=diagnosis_report,
                passed=eval_res.passed,
            )
            self._iterations.append(iter_record)
            context.prior_iterations.append(iter_record)
            if self._callback:
                self._callback(iter_record)
            if eval_res.passed and self._config.stop_on_first_pass:
                # Safe checkpoint 3: before accepting pass, ensure no invalidation arrived during verification
                had_inv3, can_cont3, inv_reason3 = self._check_and_reconcile_invalidation(context)
                if had_inv3:
                    if not can_cont3:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=[inv_reason3],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    invalidation_replan_count += 1
                    if invalidation_replan_count > max_invalidation_replans:
                        from autoforge_execution.models import EvaluationStatus
                        last_eval = EvaluationResult(
                            status=EvaluationStatus.FAILED,
                            failures=["Exceeded maximum invalidation re-plan attempts."],
                        )
                        context.last_evaluation = last_eval
                        self._status = LoopStatus.FAILED
                        return False, produced_artifacts, last_eval
                    current_iteration = 0
                    continue
                self._status = LoopStatus.COMPLETED
                return True, produced_artifacts, eval_res
            if (consecutive_failures >= self._config.max_consecutive_failures
                and current_iteration >= self._config.max_iterations):
                break
        passed = last_eval is not None and last_eval.passed
        if passed:
            self._status = LoopStatus.COMPLETED
        elif self._status not in (LoopStatus.TIMED_OUT, LoopStatus.CANCELLED):
            self._status = LoopStatus.FAILED
        return passed, produced_artifacts, last_eval

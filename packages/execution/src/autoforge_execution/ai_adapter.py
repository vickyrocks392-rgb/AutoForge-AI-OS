"""
AI Adapter for Execution Platform — bridges workers to AI Infrastructure Platform.

Preserves provider agnosticism and local-first routing by dispatching reasoning
tasks (planning, coding, failure diagnosis, repair) through AI Infrastructure's
ModelRouter / ExecutionContinuityService and capturing real execution telemetry.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Protocol, runtime_checkable

from autoforge_ai_infrastructure.adapters.base import extract_all_json_payloads
from autoforge_ai_infrastructure.execution import (
    ExecutionRequest,
    ExecutionResult,
    RoutedModelExecutor,
)
from autoforge_ai_infrastructure.metadata import (
    CapabilityIds,
    DeploymentMode,
    ModelQuery,
    RoutingRequest,
)
from autoforge_ai_infrastructure.router import ModelRouterService

from autoforge_execution.context import ExecutionContext
from autoforge_execution.models import DiagnosisReport
from autoforge_execution.evidence import assemble_evidence

logger = logging.getLogger(__name__)


class JsonEditExtractionError(RuntimeError):
    """Raised when model output fails deterministic JSON edit extraction or validation."""

    def __init__(self, message: str, *, diagnostics: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.diagnostics: dict[str, Any] = dict(diagnostics or {})


def _validate_relative_edit_path(raw_path: Any) -> str:
    """Validate and normalize a relative file path for an edit entry."""
    if not isinstance(raw_path, str):
        raise ValueError(f"edit path must be a string, got {type(raw_path).__name__}")
    path = raw_path.strip()
    if not path:
        raise ValueError("edit path must not be empty")
    if "\x00" in path:
        raise ValueError("edit path must not contain null bytes")
    if path.startswith("/") or path.startswith("\\"):
        raise ValueError(f"edit path must be relative, got absolute path '{path}'")
    if len(path) >= 2 and path[1] == ":" and path[0].isalpha():
        raise ValueError(f"edit path must be relative, got drive path '{path}'")
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    parts = [p for p in normalized.split("/") if p]
    if not parts or any(p in ("..", ".") for p in parts):
        raise ValueError(f"edit path contains disallowed traversal segment: '{path}'")
    return "/".join(parts)


def extract_and_validate_file_edits(output: dict[str, Any] | str) -> list[dict[str, str]]:
    """Deterministically extract and validate file_edits from model execution output.

    Rejects truncated, malformed, or partially invalid edit lists (never applies
    partial edits). Preserves diagnostic details in JsonEditExtractionError.
    """
    if isinstance(output, str):
        out: dict[str, Any] = {"content": output}
    elif isinstance(output, dict):
        out = output
    else:
        raise JsonEditExtractionError(
            f"Unexpected output type for file edits: {type(output).__name__}",
            diagnostics={"reason": "invalid_output_type", "output_type": type(output).__name__},
        )

    finish_reason = str(out.get("finish_reason", "") or "")
    raw_content = out.get("content")
    content_str = str(raw_content) if raw_content is not None else ""
    base_diag: dict[str, Any] = {
        "finish_reason": finish_reason or None,
        "content_length": len(content_str),
        "content_preview": content_str[:240] if content_str else "",
    }

    candidates: list[Any] = []
    if "file_edits" in out and out["file_edits"] is not None:
        candidates.append(out["file_edits"])
    if "files" in out and out["files"] is not None:
        candidates.append(out["files"])
    so = out.get("structured_output")
    if isinstance(so, dict):
        if "file_edits" in so and so["file_edits"] is not None:
            candidates.append(so["file_edits"])
        elif "files" in so and so["files"] is not None:
            candidates.append(so["files"])
    elif isinstance(so, list):
        candidates.append(so)

    if not candidates and content_str:
        for payload in extract_all_json_payloads(content_str):
            if isinstance(payload, dict):
                if "file_edits" in payload:
                    candidates.append(payload["file_edits"])
                elif "files" in payload:
                    candidates.append(payload["files"])
            elif isinstance(payload, list):
                candidates.append(payload)

    if not candidates:
        reason = "truncated_output" if finish_reason == "length" else "no_json_edits_found"
        raise JsonEditExtractionError(
            f"Failed to extract JSON file_edits ({reason}, finish_reason={finish_reason!r})",
            diagnostics={**base_diag, "reason": reason},
        )

    last_error: str = "no_valid_edits_candidate"
    for edits in candidates:
        if not isinstance(edits, list):
            last_error = f"file_edits must be a list, got {type(edits).__name__}"
            continue
        if not edits:
            last_error = "file_edits list is empty"
            continue

        validated: list[dict[str, str]] = []
        seen_paths: set[str] = set()
        entry_error: str | None = None
        for idx, entry in enumerate(edits):
            if not isinstance(entry, dict):
                entry_error = f"edit[{idx}] must be an object, got {type(entry).__name__}"
                break
            if "path" not in entry or "content" not in entry:
                entry_error = f"edit[{idx}] missing required 'path' or 'content' key"
                break
            if not isinstance(entry["content"], str):
                entry_error = f"edit[{idx}].content must be a string, got {type(entry['content']).__name__}"
                break
            try:
                clean_path = _validate_relative_edit_path(entry["path"])
            except ValueError as ve:
                entry_error = f"edit[{idx}] invalid path: {ve}"
                break
            if clean_path in seen_paths:
                entry_error = f"edit[{idx}] duplicate path '{clean_path}'"
                break
            seen_paths.add(clean_path)
            validated.append({"path": clean_path, "content": entry["content"]})

        if entry_error is None:
            return validated
        last_error = entry_error

    raise JsonEditExtractionError(
        f"Invalid file_edits structure: {last_error}",
        diagnostics={**base_diag, "reason": "invalid_edit_structure", "detail": last_error},
    )


@runtime_checkable
class AIEngineeringProvider(Protocol):
    """Protocol for AI reasoning services used by engineering workers."""

    async def generate_plan(self, context: ExecutionContext) -> str:
        """Formulate an initial action/implementation plan."""
        ...

    async def generate_implementation(
        self,
        context: ExecutionContext,
        plan: str,
    ) -> list[dict[str, Any]]:
        """Produce concrete file edits/actions to satisfy the plan."""
        ...

    async def diagnose_failure(
        self,
        context: ExecutionContext,
        failure_evidence: dict[str, Any],
    ) -> DiagnosisReport:
        """Analyze a test or verification failure and propose a root cause + remedy."""
        ...

    async def generate_repair(
        self,
        context: ExecutionContext,
        diagnosis: DiagnosisReport,
    ) -> list[dict[str, Any]]:
        """Generate targeted fix actions based on a diagnosed failure."""
        ...


class AIInfrastructureAdapter:
    """
    Standard AI provider implementation using autoforge_ai_infrastructure.
    Dynamically maps task context and worker effective model requirements to RoutingRequest
    and enforces capacity-aware concurrency allocation.
    """

_AI_REQUIRED_TASK_TYPES = frozenset({
    "research", "architecture", "planning", "ui_design", "backend", "frontend",
    "database", "ml", "infrastructure", "devops", "qa", "security", "performance",
    "documentation", "code_archaeology", "architecture_reconstruction",
    "legacy_data", "legacy_integration", "dependency_impact_analysis",
    "modernization_architecture", "migration_planning",
    "research_engineer", "architecture_engineer", "planning_engineer",
    "ui_designer", "backend_engineer", "frontend_engineer", "database_engineer",
    "ml_engineer", "infrastructure_engineer", "devops_engineer", "qa_engineer",
    "security_engineer", "performance_engineer", "documentation_engineer",
    "legacy_code_archaeologist", "legacy_architecture_analyst", "legacy_data_engineer",
    "legacy_integration_engineer", "dependency_impact_analyst",
    "modernization_architect", "migration_engineer",
})


class AIInfrastructureAdapter(AIEngineeringProvider):
    """
    Adapter that connects Execution Engine to AI Infrastructure services.
    Enforces capacity-aware routing, concurrency tracking, model preference preservation,
    and visible failure semantics (no silent deterministic fallbacks for AI-required workers).
    """

    def __init__(
        self,
        router: ModelRouterService | None = None,
        model_executor: Any | None = None,
        capacity_router: Any | None = None,
        allow_deterministic_fallback: bool | None = None,
    ) -> None:
        self._capacity_router = capacity_router
        self._router = router or (getattr(capacity_router, "router_service", None) if capacity_router else None)
        self._executor = model_executor
        self._allow_fallback = allow_deterministic_fallback
        self._cancellation_lookup: Any = None
        self._last_execution_result: ExecutionResult | None = None
        self._execution_history: list[ExecutionResult] = []
        # Gate 4B: content-free proof of which prompt-assembly path the last
        # operation actually took. Initialised here so it is always readable.
        self._last_prompt_observability: dict[str, Any] = {
            "context_engineering_enabled": False,
            "prompt_assembly_path": "none",
            "selected_context_count": 0,
            "budget_source": "",
            "context_window_tokens": 0,
        }

    def set_cancellation_lookup(self, lookup: Any) -> None:
        """Attach a transient cancellation lookup callable ``(execution_id, project_id) -> token | None``."""
        self._cancellation_lookup = lookup

    def _build_execution_request(
        self,
        payload: dict[str, Any],
        parameters: dict[str, Any],
        context: ExecutionContext,
        stage: str,
    ) -> ExecutionRequest:
        """Build an ExecutionRequest with correlated execution metadata (never embedding live tokens)."""
        params = dict(parameters)
        execution_id = getattr(context, "execution_id", None)
        project_id = getattr(context, "project_id", None)
        correlation_id = getattr(context, "correlation_id", None)
        task_id = getattr(context, "task_id", None)
        attempt_number = getattr(context, "attempt_number", None)
        if execution_id:
            params["execution_id"] = execution_id
        if project_id:
            params["project_id"] = project_id
        if correlation_id:
            params["correlation_id"] = correlation_id
        if task_id:
            params["task_id"] = task_id
        if stage:
            params["stage"] = stage
        if attempt_number is not None:
            params["attempt_number"] = int(attempt_number)
        return ExecutionRequest(payload=payload, parameters=params)

    @property
    def last_prompt_observability(self) -> dict[str, Any]:
        """Content-free observability for the most recent model operation.

        Deliberately exposes counts, budget provenance, and the assembly path
        only — never the assembled prompt text itself.
        """
        return dict(self._last_prompt_observability)

    @property
    def last_execution_result(self) -> ExecutionResult | None:
        return self._last_execution_result

    @property
    def execution_history(self) -> list[ExecutionResult]:
        return list(self._execution_history)

    @property
    def capacity_router(self) -> Any | None:
        return self._capacity_router

    def _record_result(self, result: ExecutionResult) -> None:
        self._last_execution_result = result
        self._execution_history.append(result)

    # -- Gate 4B: canonical prompt assembly -------------------------------
    #
    # Before Gate 4B every method in this adapter hand-assembled its prompt with
    # f-strings and called ``context.format_reasoning_prompt()``. That legacy
    # branch is the accidental bypass the gate had to remove: with Context
    # Engineering enabled the selected, budgeted, attributed context existed on
    # the ExecutionContext but was never what the model actually received.
    #
    # ``_canonical_payload`` converges the adapter onto the single canonical
    # constructor (``prompt_assembly.build_messages`` via
    # ``ExecutionContext.build_canonical_messages``). It degrades to the previous
    # payload only when Context Engineering produced nothing to deliver, which is
    # what keeps explicit CE OFF a working rollback mode.

    def _canonical_payload(
        self,
        context: ExecutionContext,
        *,
        task_name: str,
        instruction: str,
        system: str = "",
        extras: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build the provider payload from the canonical Context Engineering path.

        The returned payload carries ``messages`` — the exact ``{"role",
        "content"}`` shape ``BaseProviderAdapter.normalize_messages`` consumes —
        so no provider-specific formatting appears and no adapter change is
        required. The operation-specific instruction is appended as a final user
        turn so the model still receives its directive, while the *context body*
        comes exclusively from the canonical, budgeted selection.
        """
        messages = context.build_canonical_messages(task_name=task_name)
        if not messages:
            # Context Engineering is off, or selected nothing. Return None-ish
            # signal by omitting "messages" so the caller keeps its legacy body.
            return {**(extras or {}), "_canonical": False}

        framed: list[dict[str, str]] = []
        if system:
            framed.append({"role": "system", "content": system})
        framed.extend({"role": m["role"], "content": m["content"]} for m in messages)
        if instruction:
            framed.append({"role": "user", "content": instruction})

        return {**(extras or {}), "messages": framed, "_canonical": True}

    def _prompt_assembly_observability(
        self,
        context: ExecutionContext,
        *,
        used_canonical: bool,
    ) -> dict[str, Any]:
        """Content-free proof of which prompt-assembly path an operation used."""
        record = getattr(context, "context_assembly_record", None)
        return {
            "context_engineering_enabled": bool(
                getattr(context, "context_assembly_record", None)
            ),
            "prompt_assembly_path": (
                "canonical_context_engineering" if used_canonical else "legacy"
            ),
            "selected_context_count": len(
                getattr(context, "selected_context_items", []) or []
            ),
            "budget_source": getattr(record, "budget_source", ""),
            "context_window_tokens": getattr(record, "context_window_tokens", 0),
        }

    def _has_explicit_fallback_policy(self, context: ExecutionContext) -> bool:
        reqs = context.effective_model_requirements or {}
        policy = reqs.get("fallback_policy", "")
        if policy in {"deterministic", "allow_fallback", "mock"}:
            return True
        if hasattr(context, "input_data") and isinstance(context.input_data, dict):
            input_policy = context.input_data.get("fallback_policy", "")
            if input_policy in {"deterministic", "allow_fallback", "mock"}:
                return True
        return False

    def _should_allow_fallback(self, context: ExecutionContext | None = None) -> bool:
        """Enforce strict fail-visible policy for AI-required workers.
        
        AI-required workers must NEVER silently receive deterministic template outputs.
        Deterministic fallback is only permitted if explicitly configured.
        """
        # Explicit parameter override takes precedence
        if self._allow_fallback is False:
            return False
        if self._allow_fallback is True:
            return True

        # Explicit override via environment
        if os.environ.get("AUTOFORGE_ALLOW_DETERMINISTIC_FALLBACK", "").lower() in ("true", "1", "yes"):
            return True
        if self._allow_fallback is False and (not context or not self._has_explicit_fallback_policy(context)):
            return False
        if context is None:
            return bool(self._allow_fallback)

        if self._has_explicit_fallback_policy(context):
            return True

        # Check if task is explicitly AI-required
        reqs = context.effective_model_requirements or {}
        is_ai_required = bool(
            getattr(context, "worker_role", None) in _AI_REQUIRED_TASK_TYPES
            or reqs.get("required_capabilities")
            or reqs.get("coding_required")
            or reqs.get("structured_output_required")
            or (context.task_type in _AI_REQUIRED_TASK_TYPES)
        )
        if is_ai_required:
            return False

        # Fallback is permitted for unconfigured generic execution contexts with no model requirements
        if self._allow_fallback is None and not self._executor and not (self._router or self._capacity_router):
            return True

        return False

    def _build_routing_request(
        self,
        context: ExecutionContext,
        default_capability: str | None = None,
    ) -> RoutingRequest:
        reqs = context.effective_model_requirements or {}

        # 1. Required capabilities from effective requirements
        caps = set(reqs.get("required_capabilities") or reqs.get("capabilities") or [])
        if not caps and default_capability:
            caps.add(default_capability)
        elif not caps:
            caps.add(CapabilityIds.TEXT_GENERATION)

        # 2. Min context window
        min_context = reqs.get("min_context_window_tokens") or reqs.get("min_context") or 1024

        # 3. Allowed deployment modes (Privacy)
        privacy = reqs.get("privacy_policy", "local_only")
        allowed_deployments = (
            frozenset({DeploymentMode.LOCAL}) if privacy == "local_only" else None
        )

        # 4. Excluded / Preferred Providers
        excluded_providers = set(reqs.get("excluded_provider_ids") or [])
        target_node = reqs.get("node_id") or reqs.get("target_node_id") or reqs.get("preferred_provider")
        if target_node == "local-hp":
            excluded_providers.add("local-m1")
        elif target_node == "local-m1":
            excluded_providers.add("local-hp")

        # 5. Worker-specific intelligence preferences
        quality_priority = reqs.get("quality_priority") or reqs.get("quality_tier")
        latency_priority = reqs.get("latency_priority")
        reliability_minimum = reqs.get("reliability_minimum")
        preferred_caps = reqs.get("preferred_capabilities") or []

        return RoutingRequest(
            required_capabilities=frozenset(caps),
            preferred_capabilities=frozenset(preferred_caps),
            min_context_window_tokens=min_context,
            allowed_deployment_modes=allowed_deployments,
            excluded_provider_ids=frozenset(excluded_providers),
            quality_priority=int(quality_priority) if quality_priority is not None else None,
            latency_priority=latency_priority,
            reliability_minimum=float(reliability_minimum) if reliability_minimum is not None else None,
        )

    async def _execute_request(
        self,
        req: ExecutionRequest,
        routing: RoutingRequest,
    ) -> ExecutionResult:
        """Execute a model request through the bound executor.

        Supports three executor types:
        1. ExecutionContinuityService — routing + retry + failover
        2. RoutedModelExecutor — routing + single execution
        3. ExecutorRegistry — direct execution (requires router for target resolution)
        """
        if self._executor is None:
            raise RuntimeError("No model executor is bound to AIInfrastructureAdapter")

        from autoforge_ai_infrastructure.execution import (
            ExecutionTarget,
            ExecutorRegistry,
            execute_attempt,
        )

        # Propagate transient cancellation lookup to underlying executor/adapters if set
        if self._cancellation_lookup is not None:
            if hasattr(self._executor, "set_cancellation_lookup"):
                try:
                    self._executor.set_cancellation_lookup(self._cancellation_lookup)
                except Exception:
                    pass
            elif isinstance(self._executor, ExecutorRegistry):
                for _pid in self._executor.list_providers():
                    _prov = self._executor.get(_pid)
                    if _prov is not None and hasattr(_prov, "set_cancellation_lookup"):
                        try:
                            _prov.set_cancellation_lookup(self._cancellation_lookup)
                        except Exception:
                            pass

        # Handle CapacityAwareRouter allocation if available
        cap_mgr = getattr(self._capacity_router, "capacity_manager", None) if self._capacity_router else None
        allocated_model = None

        if self._capacity_router is not None:
            req_dict = {
                "required_capabilities": list(routing.required_capabilities),
                "preferred_capabilities": list(routing.preferred_capabilities),
                "min_context_window_tokens": routing.min_context_window_tokens,
                "privacy_policy": "local_only" if routing.allowed_deployment_modes == frozenset({DeploymentMode.LOCAL}) else "any",
                "quality_priority": routing.quality_priority,
                "latency_priority": routing.latency_priority,
                "reliability_minimum": routing.reliability_minimum,
            }
            model_meta, candidate = await self._capacity_router.route_task(req_dict)
            allocated_model = model_meta
            if cap_mgr:
                await cap_mgr.acquire_slot(model_meta.model_id, model_meta.provider_id)

        try:
            if isinstance(self._executor, ExecutorRegistry):
                if allocated_model is not None:
                    target = ExecutionTarget(
                        model_id=allocated_model.model_id,
                        provider_id=allocated_model.provider_id,
                    )
                else:
                    if self._router is None:
                        raise RuntimeError(
                            "AIInfrastructureAdapter has an ExecutorRegistry but no ModelRouterService; "
                            "cannot resolve a model target for execution"
                        )
                    decision = self._router.route(routing)
                    candidate = decision.selected
                    target = ExecutionTarget(
                        model_id=candidate.model.model_id,
                        provider_id=candidate.model.provider_id,
                    )

                # DEF-18L-02: honour the routed model's declared output budget.
                #
                # The Capability Registry already declares ``max_output_tokens``
                # per model, but the request never carried one, so the local
                # runtime applied its own small default and returned
                # ``finish_reason="length"`` -- a truncated response that
                # contains no parseable ``file_edits``. Real deliverables
                # therefore could not be produced at all.
                #
                # The budget is taken from the model the router ACTUALLY
                # selected, so it stays provider-neutral and introduces no new
                # constant or hard-coded limit. An explicit caller-supplied
                # budget is never overridden.
                selected_model = (
                    allocated_model if allocated_model is not None
                    else getattr(candidate, "model", None)
                )
                declared_budget = getattr(selected_model, "max_output_tokens", None)
                if declared_budget and "max_tokens" not in (req.parameters or {}):
                    # ``ExecutionRequest`` is a frozen model, so the budget is
                    # applied by rebuilding the request rather than mutating it.
                    req = req.model_copy(
                        update={
                            "parameters": {
                                **(req.parameters or {}),
                                "max_tokens": int(declared_budget),
                            }
                        }
                    )

                return await execute_attempt(self._executor, req, target)

            try:
                # Try ExecutionContinuityService signature
                return await self._executor.execute(
                    payload=req.payload,
                    routing_request=routing,
                    parameters=req.parameters,
                    timeout_seconds=req.timeout_seconds,
                )
            except TypeError:
                # Fallback to RoutedModelExecutor signature
                return await self._executor.execute(req, routing)
        finally:
            if cap_mgr and allocated_model is not None:
                await cap_mgr.release_slot(allocated_model.model_id)

    async def generate_plan(self, context: ExecutionContext) -> str:
        if self._executor and (self._router or self._capacity_router):
            system_msg = (
                "You are an expert software engineering assistant. "
                "Produce a structured, high-level, step-by-step implementation plan for the given task."
            )
            # Gate 4B: the prompt body comes from the canonical Context
            # Engineering selection. The fixed planning directive below is the
            # operation's instruction, not context, so it rides as a final turn.
            planning_instruction = (
                f"Produce the implementation plan covering:\n"
                f"1. Architecture & components\n"
                f"2. Data models & schemas\n"
                f"3. API endpoints & validation\n"
                f"4. Testing strategy\n"
                f"5. Documentation"
            )
            # Phase 18-D: append retrieved-knowledge evidence block
            evidence_block = assemble_evidence(context.retrieved_knowledge)
            if evidence_block:
                planning_instruction = f"{planning_instruction}\n\n{evidence_block}"
            max_toks = (
                context.effective_model_requirements.get("max_tokens")
                or context.effective_model_requirements.get("max_output_tokens")
                or 350
            )
            payload = self._canonical_payload(
                context,
                task_name=context.task_name,
                system=system_msg,
                instruction=planning_instruction,
                extras={
                    "task": "plan",
                    "prompt": (
                        f"Task: {context.task_name}\n"
                        f"Description:\n{context.task_description}"
                    ),
                    "context": context.format_reasoning_prompt(1),
                },
            )
            canonical = bool(payload.pop("_canonical", False))
            req = self._build_execution_request(
                payload=payload,
                parameters={"temperature": 0.2, "max_tokens": int(max_toks)},
                context=context,
                stage="PLAN",
            )
            routing = self._build_routing_request(
                context, default_capability=CapabilityIds.REASONING
            )
            try:
                res: ExecutionResult = await self._execute_request(req, routing)
                self._record_result(res)
                self._last_prompt_observability = self._prompt_assembly_observability(
                    context, used_canonical=canonical
                )
                plan_text = res.output.get("plan") or res.output.get("content")
                if plan_text:
                    return str(plan_text).strip()
            except Exception as e:
                logger.warning(f"Model plan generation failed: {e}")
                if not self._should_allow_fallback(context):
                    raise

        if not self._should_allow_fallback(context):
            raise RuntimeError(
                f"AI reasoning execution failed or was not configured for task '{context.task_name}'. "
                "Deterministic fallback is disabled for this AI-required worker."
            )
        return f"Implementation plan for {context.task_name}: analyze requirements, inspect files, apply edits, and verify."

    async def generate_implementation(
        self,
        context: ExecutionContext,
        plan: str,
    ) -> list[dict[str, Any]]:
        if self._executor and (self._router or self._capacity_router):
            # Gate 4B: canonical Context Engineering prompt body. The edit
            # directive and the plan are the operation's inputs, not context, so
            # they ride as the final instruction turn.
            payload = self._canonical_payload(
                context,
                task_name=context.task_name,
                system=(
                    "You are an expert software engineer implementing software "
                    "tasks. Always output valid JSON."
                ),
                instruction=(
                    f"Plan:\n{plan}\n\n"
                    f"Generate the exact file modifications required. "
                    f"Return JSON format:\n"
                    f'{{"file_edits": [{{"path": "relative/path/to/file.py", '
                    f'"content": "complete file content"}}]}}'
                ),
                extras={
                    "task": "implementation",
                    "prompt": (
                        f"You are an expert software engineer implementing a "
                        f"software task.\n"
                        f"Task: {context.task_name}\n"
                        f"Plan: {plan}\n"
                        f"Context: {context.format_reasoning_prompt(1)}\n\n"
                        f"Generate the exact file modifications required. "
                        f"Return JSON format:\n"
                        f'{{"file_edits": [{{"path": "relative/path/to/file.py", '
                        f'"content": "complete file content"}}]}}'
                    ),
                    "plan": plan,
                    "format": "json",
                    "structured_output": True,
                },
            )
            canonical = bool(payload.pop("_canonical", False))
            impl_params: dict[str, Any] = {
                "temperature": 0.1,
                "structured_output": True,
                "max_tokens": int(
                    context.effective_model_requirements.get("max_tokens")
                    or context.effective_model_requirements.get("max_output_tokens")
                    or 2048
                ),
            }
            req = self._build_execution_request(
                payload=payload,
                parameters=impl_params,
                context=context,
                stage="IMPLEMENT",
            )
            routing = self._build_routing_request(
                context, default_capability=CapabilityIds.CODE_GENERATION
            )
            try:
                res: ExecutionResult = await self._execute_request(req, routing)
                self._record_result(res)
                self._last_prompt_observability = self._prompt_assembly_observability(
                    context, used_canonical=canonical
                )
                out = res.output
                return extract_and_validate_file_edits(out)
            except JsonEditExtractionError as e:
                logger.warning(
                    "Model implementation JSON edit extraction failed for task '%s': %s | diagnostics=%s",
                    context.task_name,
                    e,
                    e.diagnostics,
                )
                if not self._should_allow_fallback(context):
                    raise JsonEditExtractionError(
                        f"AI implementation generation failed for task '{context.task_name}': {e}. "
                        "Deterministic fallback is disabled for this AI-required worker.",
                        diagnostics=e.diagnostics,
                    ) from e
            except Exception as e:
                logger.warning(f"Model implementation generation failed: {e}")
                if not self._should_allow_fallback(context):
                    raise

        # Check if fallback is explicitly permitted
        if self._should_allow_fallback(context):
            input_files = context.input_data.get("files") or context.input_data.get("file_edits")
            if isinstance(input_files, list):
                return input_files
            if isinstance(input_files, dict):
                return [{"path": k, "content": v} for k, v in input_files.items()]
            return []

        raise RuntimeError(
            f"AI implementation generation failed or was not configured for task '{context.task_name}'. "
            "Deterministic fallback is disabled for this AI-required worker."
        )

    async def diagnose_failure(
        self,
        context: ExecutionContext,
        failure_evidence: dict[str, Any],
    ) -> DiagnosisReport:
        if self._executor and (self._router or self._capacity_router):
            # Gate 4B: canonical Context Engineering prompt body; the failure
            # evidence is the operation's input and rides as the final turn.
            diagnose_instruction = (
                "Analyze the following verification or test failure and diagnose the root cause.\n"
                "IMPORTANT: Distinguish runtime exceptions (e.g. TypeError, ValueError, AttributeError, "
                "KeyError, IndexError, ImportError, SyntaxError) from assertion/logic failures. "
                "Ground your root_cause, failure_mechanism, and suggested_fix strictly in the captured "
                "`exceptions`, `failed_tests`, `exit_code`, and `stdout` traceback evidence below. "
                "Do NOT invent precedence or logic bugs that contradict the actual exception.\n"
                f"Failure Evidence: {json.dumps(failure_evidence, indent=2)}"
                "\n\nReturn JSON format:\n"
                '{"root_cause": "description of root cause", '
                '"failure_mechanism": "how it failed (citing exact exception type/message if present)", '
                '"affected_files": ["path/to/file.py"], '
                '"suggested_fix": "concrete minimal fix", '
                '"confidence_score": 0.95}'
            )
            payload = self._canonical_payload(
                context,
                task_name=context.task_name,
                system=(
                    "You are an automated software test failure diagnosis "
                    "expert. Ground every claim in the captured exception and traceback evidence. Output JSON only."
                ),
                instruction=diagnose_instruction,
                extras={
                    "task": "diagnose",
                    "prompt": f"Task: {context.task_name}\n{diagnose_instruction}",
                    "evidence": failure_evidence,
                    "format": "json",
                    "structured_output": True,
                },
            )
            canonical = bool(payload.pop("_canonical", False))
            req = self._build_execution_request(
                payload=payload,
                parameters={"temperature": 0.1, "structured_output": True},
                context=context,
                stage="DIAGNOSE",
            )
            routing = self._build_routing_request(
                context, default_capability=CapabilityIds.REASONING
            )
            try:
                res: ExecutionResult = await self._execute_request(req, routing)
                self._record_result(res)
                self._last_prompt_observability = self._prompt_assembly_observability(
                    context, used_canonical=canonical
                )
                out = res.output
                struct = out.get("structured_output") if isinstance(out.get("structured_output"), dict) else out
                
                if isinstance(struct, dict) and "root_cause" in struct:
                    return DiagnosisReport(
                        root_cause=str(struct.get("root_cause", "Execution or test check failed")),
                        failure_mechanism=str(struct.get("failure_mechanism", str(failure_evidence))),
                        affected_files=list(struct.get("affected_files", [])),
                        suggested_fix=str(struct.get("suggested_fix", "Apply necessary fixes to passing condition")),
                        confidence_score=float(struct.get("confidence_score", 0.9)),
                    )
            except Exception as e:
                logger.warning(f"Model diagnosis generation failed: {e}")
                if not self._should_allow_fallback(context):
                    raise

        if not self._should_allow_fallback(context):
            raise RuntimeError(
                f"AI diagnosis execution failed or was not configured for task '{context.task_name}'."
            )

        # Fallback diagnosis from evidence
        stderr = failure_evidence.get("stderr", "")
        stdout = failure_evidence.get("stdout", "")
        failures = failure_evidence.get("failures", [])

        cause = failures[0] if failures else (stderr.strip() or stdout.strip() or "Non-zero exit code detected")
        return DiagnosisReport(
            root_cause=f"Test/command failure: {cause[:200]}",
            failure_mechanism=stderr[:400] or stdout[:400],
            affected_files=context.project_files,
            suggested_fix="Correct the logic in affected files to satisfy the tests",
            confidence_score=0.85,
        )

    async def generate_repair(
        self,
        context: ExecutionContext,
        diagnosis: DiagnosisReport,
    ) -> list[dict[str, Any]]:
        empty_output_detail: str | None = None
        if self._executor and (self._router or self._capacity_router):
            # Gate 4B: canonical Context Engineering prompt body; the diagnosis,
            # failure evidence, and current affected file contents ride as the
            # final turn so the model repairs the actual failing code rather
            # than rewriting from memory.
            diagnosis_json = diagnosis.model_dump_json(indent=2)
            evidence_sections: list[str] = [f"Diagnosis:\n{diagnosis_json}"]

            if context.last_evaluation is not None:
                eval_summary: dict[str, Any] = {
                    "status": context.last_evaluation.status.value,
                    "failures": list(context.last_evaluation.failures or []),
                }
                if context.last_evaluation.test_results is not None:
                    eval_summary["test_results"] = (
                        context.last_evaluation.test_results.model_dump()
                    )
                if context.last_evaluation.execution_results:
                    last_cmd = context.last_evaluation.execution_results[-1]
                    eval_summary["exit_code"] = last_cmd.exit_code
                    if last_cmd.stderr.strip():
                        eval_summary["stderr_tail"] = last_cmd.stderr.strip()[-1000:]
                evidence_sections.append(
                    f"Last Evaluation:\n{json.dumps(eval_summary, indent=2)}"
                )

            # Verification command so the model knows what must pass
            verif_cmds = (context.input_data or {}).get("verification_commands")
            if isinstance(verif_cmds, list) and verif_cmds:
                first_cmd = verif_cmds[0]
                cmd_str = (
                    " ".join(str(x) for x in first_cmd)
                    if isinstance(first_cmd, list)
                    else str(first_cmd)
                )
                evidence_sections.append(f"Verification Command:\n{cmd_str}")

            # Compact prior repair history
            if context.prior_iterations:
                history_lines: list[str] = []
                for rec in context.prior_iterations[-4:]:
                    sline = (
                        rec.evaluation.test_results.raw_summary_line
                        if rec.evaluation and rec.evaluation.test_results
                        else ""
                    )
                    rc = rec.diagnosis.root_cause[:160] if rec.diagnosis else ""
                    history_lines.append(
                        f"- iter {rec.iteration}: passed={rec.passed}, "
                        f"files={rec.changed_files}, summary={sline!r}, diag={rc!r}"
                    )
                evidence_sections.append(
                    "Prior Repair Attempts:\n" + "\n".join(history_lines)
                )

            affected_contents: list[str] = []
            for rel_path in diagnosis.affected_files or []:
                content = (context.file_contents or {}).get(rel_path)
                if content is None:
                    candidate = context.workspace_root / rel_path
                    try:
                        if candidate.is_file():
                            content = candidate.read_text(encoding="utf-8")
                    except OSError:
                        content = None
                if content is not None:
                    affected_contents.append(
                        f"--- {rel_path} ---\n{content[:8000]}"
                    )
            if affected_contents:
                evidence_sections.append(
                    "Current File Contents:\n" + "\n\n".join(affected_contents)
                )

            evidence_block = "\n\n".join(evidence_sections)
            repair_instruction = (
                f"Given the following diagnosis and failure evidence, "
                f"generate the minimal repaired file content.\n"
                f"Do NOT modify test files or test expectations, and do NOT suppress failures.\n"
                f"{evidence_block}\n\n"
                f"Return ONLY valid JSON with no markdown commentary:\n"
                f'{{"file_edits": [{{"path": "relative/path/to/file.py", '
                f'"content": "complete repaired file content"}}]}}'
            )
            payload = self._canonical_payload(
                context,
                task_name=context.task_name,
                system="You are a software repair expert fixing code defects. Output JSON only.",
                instruction=repair_instruction,
                extras={
                    "task": "repair",
                    "prompt": f"Task: {context.task_name}\n\n{repair_instruction}",
                    "diagnosis": diagnosis.model_dump(),
                    "format": "json",
                    "structured_output": True,
                },
            )
            canonical = bool(payload.pop("_canonical", False))
            params: dict[str, Any] = {"temperature": 0.1, "structured_output": True}
            max_toks = (
                context.effective_model_requirements.get("max_tokens")
                or context.effective_model_requirements.get("max_output_tokens")
            )
            if max_toks:
                params["max_tokens"] = int(max_toks)
            req = self._build_execution_request(
                payload=payload,
                parameters=params,
                context=context,
                stage="REPAIR",
            )
            routing = self._build_routing_request(
                context, default_capability=CapabilityIds.CODE_GENERATION
            )
            try:
                res: ExecutionResult = await self._execute_request(req, routing)
                self._record_result(res)
                self._last_prompt_observability = self._prompt_assembly_observability(
                    context, used_canonical=canonical
                )
                out = res.output if isinstance(res.output, dict) else {}

                edits = out.get("file_edits")
                if not edits and isinstance(out.get("structured_output"), dict):
                    edits = out["structured_output"].get("file_edits")
                elif not edits and isinstance(out.get("structured_output"), list):
                    edits = out["structured_output"]

                if isinstance(edits, list) and edits:
                    parsed_edits = [
                        {"path": str(e.get("path", "")), "content": str(e.get("content", ""))}
                        for e in edits
                        if isinstance(e, dict) and "path" in e and "content" in e
                    ]
                    if parsed_edits:
                        return parsed_edits

                finish_reason = out.get("finish_reason")
                out_tokens = out.get("output_tokens")
                has_struct = out.get("structured_output") is not None
                preview = str(out.get("content", ""))[:200].replace("\n", "\\n")
                empty_output_detail = (
                    f"no valid file_edits extracted (finish_reason={finish_reason!r}, "
                    f"output_tokens={out_tokens!r}, structured_output={has_struct}, "
                    f"content_preview={preview!r})"
                )
                logger.warning(
                    "Model repair response had no extractable file_edits for task '%s': %s",
                    context.task_name,
                    empty_output_detail,
                )
            except Exception as e:
                logger.warning(f"Model repair generation failed: {e}")
                if not self._should_allow_fallback(context):
                    raise

        if self._should_allow_fallback(context):
            repair_files = context.input_data.get("repair_files") or context.input_data.get("repair_edits")
            if isinstance(repair_files, list):
                return repair_files
            if isinstance(repair_files, dict):
                return [{"path": k, "content": v} for k, v in repair_files.items()]
            return []

        detail_suffix = f" Detail: {empty_output_detail}" if empty_output_detail else ""
        raise RuntimeError(
            f"AI repair execution failed or was not configured for task '{context.task_name}'.{detail_suffix}"
        )

"""True Multimodel Registry and Routing Layer for AutoForge (Fix 3).

Registers the three distinct models:
1. AUTHORITY: mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B (apache-2.0)
2. LIGHTWEIGHT CODING: mlx-community/Qwen2.5-Coder-3B-Instruct-4bit (qwen-research)
3. LIGHTWEIGHT GENERAL: mlx-community/Qwen2.5-3B-Instruct-4bit (qwen-research)

Enforces strict subordination:
- Lightweight 3B models handle bounded, low-risk tasks only.
- High-impact, security, architectural, debugging, dependency/invalidation, and
  final approval tasks always route to the 18B authority model.
- Any 3B failure or validation/confidence insufficiency escalates to the 18B.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import threading
from typing import Any, Awaitable, Callable


AUTHORITY_MODEL_ID = "mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B"
LIGHTWEIGHT_CODING_MODEL_ID = "mlx-community/Qwen2.5-Coder-3B-Instruct-4bit"
LIGHTWEIGHT_GENERAL_MODEL_ID = "mlx-community/Qwen2.5-3B-Instruct-4bit"


class ModelRole(str, Enum):
    AUTHORITY = "authority"
    LIGHTWEIGHT_CODING = "lightweight_coding"
    LIGHTWEIGHT_GENERAL = "lightweight_general"


class TaskCategory(str, Enum):
    # Lightweight General (3B General)
    SIMPLE_CLASSIFICATION = "simple_classification"
    SHORT_SUMMARISATION = "short_summarisation"
    FORMATTING_EXTRACTION = "formatting_extraction"
    TEST_OUTPUT_CATEGORISATION = "test_output_categorisation"

    # Lightweight Coding (3B Coding)
    SIMPLE_CODE_EXPLANATION = "simple_code_explanation"
    CODE_INSPECTION = "code_inspection"
    BOUNDED_CODE_FORMATTING = "bounded_code_formatting"

    # Authority (18B)
    COMPLEX_IMPLEMENTATION = "complex_implementation"
    ARCHITECTURAL_DECISION = "architectural_decision"
    DIFFICULT_DEBUGGING = "difficult_debugging"
    SECURITY_REASONING = "security_reasoning"
    DEPENDENCY_INVALIDATION = "dependency_invalidation"
    FINAL_REVIEW_APPROVAL = "final_review_approval"
    ESCALATED_FROM_LIGHTWEIGHT = "escalated_from_lightweight"


@dataclass(frozen=True)
class MultimodelSpec:
    model_id: str
    display_name: str
    role: ModelRole
    license_id: str
    usage_restriction: str | None = None


MULTIMODEL_REGISTRY: dict[ModelRole, MultimodelSpec] = {
    ModelRole.AUTHORITY: MultimodelSpec(
        model_id=AUTHORITY_MODEL_ID,
        display_name="KAT-Coder V2.5 Dev OptiQ 18B",
        role=ModelRole.AUTHORITY,
        license_id="apache-2.0",
        usage_restriction=None,
    ),
    ModelRole.LIGHTWEIGHT_CODING: MultimodelSpec(
        model_id=LIGHTWEIGHT_CODING_MODEL_ID,
        display_name="Qwen2.5-Coder 3B Instruct",
        role=ModelRole.LIGHTWEIGHT_CODING,
        license_id="qwen-research",
        usage_restriction="Non-commercial / research use only (Qwen Research License).",
    ),
    ModelRole.LIGHTWEIGHT_GENERAL: MultimodelSpec(
        model_id=LIGHTWEIGHT_GENERAL_MODEL_ID,
        display_name="Qwen2.5 3B Instruct",
        role=ModelRole.LIGHTWEIGHT_GENERAL,
        license_id="qwen-research",
        usage_restriction="Non-commercial / research use only (Qwen Research License).",
    ),
}

_LIGHTWEIGHT_GENERAL_CATEGORIES = frozenset({
    TaskCategory.SIMPLE_CLASSIFICATION,
    TaskCategory.SHORT_SUMMARISATION,
    TaskCategory.FORMATTING_EXTRACTION,
    TaskCategory.TEST_OUTPUT_CATEGORISATION,
})

_LIGHTWEIGHT_CODING_CATEGORIES = frozenset({
    TaskCategory.SIMPLE_CODE_EXPLANATION,
    TaskCategory.CODE_INSPECTION,
    TaskCategory.BOUNDED_CODE_FORMATTING,
})


@dataclass
class MultimodelRoutingRecord:
    task_category: str
    selected_model_id: str
    model_role: str
    reason: str
    escalated: bool = False
    escalation_reason: str = ""
    fallback_from_model_id: str | None = None
    validation_passed: bool | None = None
    actual_model_used: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class MultimodelRouter:
    """Deterministic multimodel router with explicit 18B authority escalation."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._history: list[MultimodelRoutingRecord] = []

    @property
    def routing_history(self) -> list[MultimodelRoutingRecord]:
        with self._lock:
            return list(self._history)

    def select_model(
        self,
        task_category: TaskCategory | str,
        *,
        complexity: str = "medium",
        high_impact: bool = False,
        requires_approval: bool = False,
        escalate_to_authority: bool = False,
    ) -> MultimodelRoutingRecord:
        cat = TaskCategory(task_category) if not isinstance(task_category, TaskCategory) else task_category

        if escalate_to_authority:
            role = ModelRole.AUTHORITY
            reason = f"Explicit authority escalation requested for category={cat.value}"
            escalated = True
            esc_reason = "explicit_escalation"
        elif high_impact or requires_approval or complexity.lower() == "high":
            role = ModelRole.AUTHORITY
            reason = (
                f"Authority required (high_impact={high_impact}, "
                f"requires_approval={requires_approval}, complexity={complexity}) for {cat.value}"
            )
            escalated = False
            esc_reason = ""
        elif cat in _LIGHTWEIGHT_GENERAL_CATEGORIES:
            role = ModelRole.LIGHTWEIGHT_GENERAL
            reason = f"Low-risk bounded general task '{cat.value}' routed to lightweight general 3B"
            escalated = False
            esc_reason = ""
        elif cat in _LIGHTWEIGHT_CODING_CATEGORIES:
            role = ModelRole.LIGHTWEIGHT_CODING
            reason = f"Low-risk bounded coding task '{cat.value}' routed to lightweight coding 3B"
            escalated = False
            esc_reason = ""
        else:
            role = ModelRole.AUTHORITY
            reason = f"Authority task category '{cat.value}' routed to 18B authority"
            escalated = False
            esc_reason = ""

        spec = MULTIMODEL_REGISTRY[role]
        rec = MultimodelRoutingRecord(
            task_category=cat.value,
            selected_model_id=spec.model_id,
            model_role=role.value,
            reason=reason,
            escalated=escalated,
            escalation_reason=esc_reason,
        )
        with self._lock:
            self._history.append(rec)
        return rec

    async def execute_with_escalation(
        self,
        task_category: TaskCategory | str,
        runner: Callable[[str], Awaitable[Any]],
        *,
        validator: Callable[[Any], tuple[bool, str]] | None = None,
        complexity: str = "medium",
        high_impact: bool = False,
        requires_approval: bool = False,
        escalate_to_authority: bool = False,
    ) -> tuple[Any, MultimodelRoutingRecord]:
        """Execute on selected model, validate, and escalate to 18B on any failure."""
        record = self.select_model(
            task_category,
            complexity=complexity,
            high_impact=high_impact,
            requires_approval=requires_approval,
            escalate_to_authority=escalate_to_authority,
        )

        selected_id = record.selected_model_id
        if selected_id == AUTHORITY_MODEL_ID:
            result = await runner(AUTHORITY_MODEL_ID)
            if validator is not None:
                ok, v_reason = validator(result)
                record.validation_passed = ok
                if not ok:
                    raise RuntimeError(f"Authority model output failed validation: {v_reason}")
            else:
                record.validation_passed = True
            record.actual_model_used = AUTHORITY_MODEL_ID
            return result, record

        # Attempt lightweight 3B execution, then validate strictly
        failure_reason = ""
        try:
            lightweight_res = await runner(selected_id)
            if validator is not None:
                ok, v_reason = validator(lightweight_res)
                if ok:
                    record.validation_passed = True
                    record.actual_model_used = selected_id
                    return lightweight_res, record
                failure_reason = f"validation_failed:{v_reason}"
            elif lightweight_res is not None and str(lightweight_res).strip():
                record.validation_passed = True
                record.actual_model_used = selected_id
                return lightweight_res, record
            else:
                failure_reason = "empty_lightweight_output"
        except Exception as exc:
            failure_reason = f"lightweight_error:{exc}"

        # Escalate to 18B authority
        record.validation_passed = False
        esc_record = MultimodelRoutingRecord(
            task_category=TaskCategory.ESCALATED_FROM_LIGHTWEIGHT.value,
            selected_model_id=AUTHORITY_MODEL_ID,
            model_role=ModelRole.AUTHORITY.value,
            reason=f"Escalated from {selected_id} after failure: {failure_reason}",
            escalated=True,
            escalation_reason=failure_reason,
            fallback_from_model_id=selected_id,
            actual_model_used=AUTHORITY_MODEL_ID,
        )
        with self._lock:
            self._history.append(esc_record)

        auth_res = await runner(AUTHORITY_MODEL_ID)
        if validator is not None:
            ok, v_reason = validator(auth_res)
            esc_record.validation_passed = ok
            if not ok:
                raise RuntimeError(f"Escalated authority model output failed validation: {v_reason}")
        else:
            esc_record.validation_passed = True
        return auth_res, esc_record

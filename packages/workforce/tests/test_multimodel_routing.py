"""Targeted tests for True Multimodel Routing (Fix 3)."""

from __future__ import annotations

import pytest

from autoforge_ai_infrastructure.adapters.local_runtime import (
    DEFAULT_AUTHORITY_MODEL,
    LIGHTWEIGHT_CODING_MODEL,
    LIGHTWEIGHT_GENERAL_MODEL,
    LocalRuntimeProviderAdapter,
)
from autoforge_ai_infrastructure.registry import InMemoryCapabilityRegistry
from autoforge_workforce.model_allocator import register_workforce_models
from autoforge_workforce.multimodel_router import (
    AUTHORITY_MODEL_ID,
    LIGHTWEIGHT_CODING_MODEL_ID,
    LIGHTWEIGHT_GENERAL_MODEL_ID,
    ModelRole,
    MultimodelRouter,
    TaskCategory,
)


class TestMultimodelRegistryAndRouting:
    def test_three_distinct_models_registered_and_aliases_preserved(self):
        registry = InMemoryCapabilityRegistry()
        register_workforce_models(registry)

        auth = registry.get_model(AUTHORITY_MODEL_ID)
        coding_3b = registry.get_model(LIGHTWEIGHT_CODING_MODEL_ID)
        general_3b = registry.get_model(LIGHTWEIGHT_GENERAL_MODEL_ID)

        assert auth is not None
        assert coding_3b is not None
        assert general_3b is not None
        assert len({auth.model_id, coding_3b.model_id, general_3b.model_id}) == 3

        adapter = LocalRuntimeProviderAdapter("local-m1")
        # Existing 18B aliases must NOT be silently remapped to either 3B
        for alias in ("qwen2.5-coder-7b", "ornith-9b", "kat-coder-v2.5-18b", DEFAULT_AUTHORITY_MODEL):
            assert adapter.resolve_model_tag(alias) == DEFAULT_AUTHORITY_MODEL
        # New 3B models resolve to their own distinct IDs
        assert adapter.resolve_model_tag(LIGHTWEIGHT_CODING_MODEL) == LIGHTWEIGHT_CODING_MODEL
        assert adapter.resolve_model_tag(LIGHTWEIGHT_GENERAL_MODEL) == LIGHTWEIGHT_GENERAL_MODEL

    def test_routing_categories_and_authority_subordination(self):
        router = MultimodelRouter()

        rec_gen = router.select_model(TaskCategory.SIMPLE_CLASSIFICATION)
        assert rec_gen.selected_model_id == LIGHTWEIGHT_GENERAL_MODEL_ID
        assert rec_gen.model_role == ModelRole.LIGHTWEIGHT_GENERAL.value

        rec_code = router.select_model(TaskCategory.SIMPLE_CODE_EXPLANATION)
        assert rec_code.selected_model_id == LIGHTWEIGHT_CODING_MODEL_ID
        assert rec_code.model_role == ModelRole.LIGHTWEIGHT_CODING.value

        for auth_cat in (
            TaskCategory.COMPLEX_IMPLEMENTATION,
            TaskCategory.ARCHITECTURAL_DECISION,
            TaskCategory.DIFFICULT_DEBUGGING,
            TaskCategory.SECURITY_REASONING,
            TaskCategory.DEPENDENCY_INVALIDATION,
            TaskCategory.FINAL_REVIEW_APPROVAL,
        ):
            rec = router.select_model(auth_cat)
            assert rec.selected_model_id == AUTHORITY_MODEL_ID
            assert rec.model_role == ModelRole.AUTHORITY.value

        # High-impact / approval / explicit escalation override lightweight categories
        rec_override = router.select_model(
            TaskCategory.SIMPLE_CODE_EXPLANATION,
            high_impact=True,
        )
        assert rec_override.selected_model_id == AUTHORITY_MODEL_ID

        rec_explicit = router.select_model(
            TaskCategory.SHORT_SUMMARISATION,
            escalate_to_authority=True,
        )
        assert rec_explicit.selected_model_id == AUTHORITY_MODEL_ID
        assert rec_explicit.escalated is True

    @pytest.mark.asyncio
    async def test_escalation_to_18b_on_lightweight_validation_failure(self):
        router = MultimodelRouter()
        calls: list[str] = []

        async def _runner(model_id: str) -> str:
            calls.append(model_id)
            if model_id == LIGHTWEIGHT_CODING_MODEL_ID:
                return "INVALID_UNSTRUCTURED_OUTPUT"
            return '{"status": "ok", "summary": "verified by 18B"}'

        def _validator(out: str) -> tuple[bool, str]:
            if out.startswith("{"):
                return True, "valid"
            return False, "not_json"

        result, rec = await router.execute_with_escalation(
            TaskCategory.CODE_INSPECTION,
            _runner,
            validator=_validator,
        )
        assert calls == [LIGHTWEIGHT_CODING_MODEL_ID, AUTHORITY_MODEL_ID]
        assert rec.escalated is True
        assert rec.fallback_from_model_id == LIGHTWEIGHT_CODING_MODEL_ID
        assert rec.actual_model_used == AUTHORITY_MODEL_ID
        assert rec.validation_passed is True
        assert "verified by 18B" in result
        assert len(router.routing_history) == 2

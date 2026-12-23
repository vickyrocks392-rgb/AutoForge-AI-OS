"""Regression and adversarial tests for frontend JSON edit extraction (Fix 2)."""

from __future__ import annotations

import pytest

from autoforge_ai_infrastructure.adapters.base import (
    extract_all_json_payloads,
    extract_json_payload,
)
from autoforge_execution.ai_adapter import (
    AIInfrastructureAdapter,
    JsonEditExtractionError,
    extract_and_validate_file_edits,
)
from autoforge_execution.context import ExecutionContext


class TestJsonEditExtraction:
    def test_valid_json_file_edits(self):
        raw = '{"file_edits": [{"path": "src/App.tsx", "content": "export default function App() { return null; }"}]}'
        edits = extract_and_validate_file_edits({"content": raw})
        assert edits == [{"path": "src/App.tsx", "content": "export default function App() { return null; }"}]

    def test_json_inside_code_fence_with_nested_backticks(self):
        raw = (
            "Here is the frontend implementation:\n"
            "```json\n"
            '{"file_edits": [{"path": "README.md", "content": "Usage:\\n```bash\\nnpm start\\n```"}]}\n'
            "```\n"
            "Let me know if you need anything else."
        )
        edits = extract_and_validate_file_edits({"content": raw})
        assert len(edits) == 1
        assert edits[0]["path"] == "README.md"
        assert "```bash" in edits[0]["content"]

    def test_json_preceded_and_followed_by_prose_with_braces(self):
        # Regression: old first-brace-to-last-brace heuristic failed when prose contained { or }
        raw = (
            "I will update {App} component in src/App.tsx.\n"
            '{"file_edits": [{"path": "./src/App.tsx", "content": "const x = { a: 1 };"}]}\n'
            "Note: remember to check {props}!"
        )
        parsed = extract_json_payload(raw)
        assert isinstance(parsed, dict)
        assert "file_edits" in parsed
        edits = extract_and_validate_file_edits({"content": raw})
        assert edits == [{"path": "src/App.tsx", "content": "const x = { a: 1 };"}]

    def test_escaped_quotes_and_raw_newlines_in_string(self):
        raw = (
            '{"file_edits": [{"path": "src/Button.tsx", "content": "export const Btn = () => {\n'
            '  return <button title=\\"Click\\">OK</button>;\n'
            '}"}]}'
        )
        edits = extract_and_validate_file_edits({"content": raw})
        assert len(edits) == 1
        assert edits[0]["path"] == "src/Button.tsx"
        assert 'title="Click"' in edits[0]["content"]

    def test_multiple_json_objects_selects_file_edits(self):
        raw = (
            '{"reasoning": "Need to update header"}\n'
            '{"file_edits": [{"path": "src/Header.tsx", "content": "export const Header = () => <header/>;"}]}'
        )
        payloads = extract_all_json_payloads(raw)
        assert len(payloads) == 2
        edits = extract_and_validate_file_edits({"content": raw})
        assert edits == [{"path": "src/Header.tsx", "content": "export const Header = () => <header/>;"}]

    def test_truncated_output_fails_closed_with_diagnostics(self):
        # Simulates Run 3 hitting max_tokens (finish_reason='length')
        truncated = '{"file_edits": [{"path": "src/App.tsx", "content": "export default function App() {\\n  return ('
        with pytest.raises(JsonEditExtractionError) as exc_info:
            extract_and_validate_file_edits({"content": truncated, "finish_reason": "length"})
        assert exc_info.value.diagnostics["reason"] == "truncated_output"
        assert exc_info.value.diagnostics["finish_reason"] == "length"

    @pytest.mark.parametrize(
        "bad_edits",
        [
            [],
            [{"path": "../secret.txt", "content": "oops"}],
            [{"path": "/etc/passwd", "content": "oops"}],
            [{"path": "C:\\Windows\\system.ini", "content": "oops"}],
            [{"path": "   ", "content": "oops"}],
            [{"path": "a.py"}],  # missing content
            [{"content": "no path"}],
            [{"path": "a.py", "content": 123}],
            # Partial valid + invalid entry must reject ALL edits (no partial application)
            [
                {"path": "src/good.tsx", "content": "ok"},
                {"path": "../../bad.tsx", "content": "evil"},
            ],
            # Duplicate path
            [
                {"path": "src/dup.tsx", "content": "v1"},
                {"path": "./src/dup.tsx", "content": "v2"},
            ],
        ],
    )
    def test_adversarial_and_malformed_structures_rejected(self, bad_edits):
        with pytest.raises(JsonEditExtractionError):
            extract_and_validate_file_edits({"file_edits": bad_edits})

    @pytest.mark.asyncio
    async def test_generate_implementation_preserves_diagnostics_on_failure(self):
        class FakeExecutor:
            async def execute(self, payload, routing_request=None, parameters=None, timeout_seconds=None):
                import uuid
                from autoforge_ai_infrastructure.execution import ExecutionResult
                return ExecutionResult(
                    execution_id=uuid.uuid4(),
                    model_id="mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B",
                    provider_id="local-m1",
                    attempts=1,
                    failovers=0,
                    output={"content": '{"file_edits": [{"path": "src/App.tsx", "content": "trunc', "finish_reason": "length"},
                )

        adapter = AIInfrastructureAdapter(
            model_executor=FakeExecutor(),
            router=object(),
            allow_deterministic_fallback=False,
        )
        ctx = ExecutionContext(
            task_id="task_21_frontend_engineer",
            task_name="POC frontend_engineer",
        )
        with pytest.raises(JsonEditExtractionError) as exc_info:
            await adapter.generate_implementation(ctx, "Build UI")
        assert "AI implementation generation failed" in str(exc_info.value)
        assert exc_info.value.diagnostics.get("reason") == "truncated_output"

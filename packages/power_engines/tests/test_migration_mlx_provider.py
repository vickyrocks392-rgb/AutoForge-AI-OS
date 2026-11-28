"""Gate 2 tests: Local MLX Inference Provider & Telemetry Integration (AC-20E-03)."""

from __future__ import annotations

from unittest.mock import patch
import pytest
import requests

from autoforge_power_engines.migration.engine import CodeMigrationPowerEngine
from autoforge_power_engines.migration.telemetry import (
    AUTHORIZED_MLX_BASE_URL,
    AUTHORIZED_MLX_MODEL,
    GenericHTTPModelProvider,
    MLXInferenceResult,
    MigrationTelemetryCollector,
)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:11434/v1",
        "http://localhost:11434/api/generate",
        "https://api.openai.com/v1",
        "https://api.anthropic.com/v1",
        "https://generativelanguage.googleapis.com/v1",
        "http://127.0.0.1:8080/v1",
        "http://192.168.1.50:19801/v1",
    ],
)
def test_provider_rejects_prohibited_endpoints(bad_url: str) -> None:
    with pytest.raises(RuntimeError, match="frozen inference policy violation"):
        GenericHTTPModelProvider(base_url=bad_url)


@pytest.mark.parametrize(
    "bad_model",
    [
        "",
        "gpt-4o",
        "claude-3-5-sonnet",
        "qwen2.5-coder:32b",
    ],
)
def test_provider_rejects_unapproved_models(bad_model: str) -> None:
    with pytest.raises(RuntimeError, match="frozen inference policy violation"):
        GenericHTTPModelProvider(default_model=bad_model)


def test_provider_fails_closed_on_unreachable_endpoint() -> None:
    provider = GenericHTTPModelProvider()
    with patch("requests.post", side_effect=requests.ConnectionError("Connection refused")):
        with pytest.raises(RuntimeError, match="connection error"):
            provider.invoke_with_telemetry("Say OK")


def test_telemetry_collector_records_inference_metrics() -> None:
    collector = MigrationTelemetryCollector("mig-test-01")
    res = MLXInferenceResult(
        content="def add(a: int, b: int) -> int:\n    return a + b",
        model=AUTHORIZED_MLX_MODEL,
        endpoint=f"{AUTHORIZED_MLX_BASE_URL}/chat/completions",
        prompt_tokens=42,
        completion_tokens=18,
        total_tokens=60,
        duration_s=0.5,
    )
    collector.record_inference(res, unit_id="unit-1", purpose="transform")
    metrics = collector.finalize()

    assert metrics.model_calls == 1
    assert metrics.prompt_tokens == 42
    assert metrics.completion_tokens == 18
    assert metrics.model_time_s == pytest.approx(0.5)
    assert metrics.llm_tokens_per_sec == pytest.approx(120.0)
    assert len(collector.inference_events) == 1
    assert collector.inference_events[0]["endpoint"] == f"{AUTHORIZED_MLX_BASE_URL}/chat/completions"


def test_engine_defaults_to_authorized_mlx_provider() -> None:
    engine = CodeMigrationPowerEngine()
    assert isinstance(engine.model_provider, GenericHTTPModelProvider)
    assert engine.model_provider.base_url == AUTHORIZED_MLX_BASE_URL
    assert engine.model_provider.default_model == AUTHORIZED_MLX_MODEL


def test_live_mlx_authority_token_generation_and_telemetry() -> None:
    provider = GenericHTTPModelProvider()
    health = provider.health_check()
    assert "data" in health or "models" in health

    collector = MigrationTelemetryCollector("mig-live-mlx")
    res = provider.invoke_with_telemetry(
        prompt="Return only the Python type-annotated signature for: def add(a, b): return a + b",
        system="You are a concise Python 3.12 code modernization assistant.",
        temperature=0.0,
        max_tokens=128,
    )
    collector.record_inference(res, unit_id="unit-live", purpose="smoke_test")
    metrics = collector.finalize()

    assert len(res.content) > 0
    assert res.prompt_tokens > 0
    assert res.completion_tokens > 0
    assert res.duration_s > 0
    assert metrics.model_calls == 1
    assert metrics.llm_tokens_per_sec > 0

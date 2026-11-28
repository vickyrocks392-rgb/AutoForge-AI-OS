"""Performance Telemetry & Traceable Observability (18-COMMERCIAL-D).

Records:
1. Deterministic performance measurements:
   - Files processed, source LOC, source NLOC, target LOC
   - Transformation time, model time, build time, test time, verification time, repair time, packaging time, wall time
   - Model calls
   - Strictly separates LLM tokens/sec from migration NLOC/hour
2. End-to-end unit traceability with secret masking.
"""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import requests
from pydantic import BaseModel, Field

AUTHORIZED_MLX_BASE_URL = "http://127.0.0.1:19801/v1"
AUTHORIZED_MLX_MODEL = "mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2"
PROHIBITED_OLLAMA_PORTS = {11434}
PROHIBITED_CLOUD_HOSTS = {
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "api.groq.com",
    "api.together.xyz",
    "openrouter.ai",
}


# Secret masking regex
SECRET_PATTERNS = [
    re.compile(r"(api[_-]?key|secret|token|password|auth[_-]?token)\s*[:=]\s*['\"][^'\"]+['\"]", re.IGNORECASE),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----.*?-----END \1PRIVATE KEY-----", re.DOTALL),
]


def mask_secrets(text: str) -> str:
    """Masks tokens, secrets, and private keys from strings."""
    masked = text
    for p in SECRET_PATTERNS:
        masked = p.sub(r"\1: '***MASKED***'", masked)
    return masked


class MigrationUnitTrace(BaseModel):
    """End-to-end audit trace for a single migration unit."""
    migration_id: str
    unit_id: str
    source_file: str
    target_file: str
    stage: str
    status: str
    model_used: Optional[str] = None
    attempts: int = 1
    repair_attempts: int = 0
    verification_verdict: str = "PENDING"
    duration_ms: float = 0.0
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_message: Optional[str] = None


class PerformanceMetrics(BaseModel):
    """
    Deterministic performance metrics for the migration run.
    Explicitly separates LLM inference metrics from engineering migration throughput.
    """
    files_processed: int = 0
    source_loc: int = 0
    source_nloc: int = 0
    target_loc: int = 0

    # Timing breakdowns (in seconds)
    transformation_time_s: float = 0.0
    model_time_s: float = 0.0
    build_time_s: float = 0.0
    test_time_s: float = 0.0
    verification_time_s: float = 0.0
    repair_time_s: float = 0.0
    packaging_time_s: float = 0.0
    total_wall_time_s: float = 0.0

    # Model inference telemetry
    model_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_tokens_per_sec: float = 0.0

    # Engineering throughput (strictly separate from tokens/sec)
    migration_nloc_per_hour: float = 0.0

    def calculate_rates(self) -> None:
        """Calculates distinct rates for LLM tokens/sec and migration NLOC/hour."""
        if self.model_time_s > 0 and (self.prompt_tokens + self.completion_tokens) > 0:
            self.llm_tokens_per_sec = (self.prompt_tokens + self.completion_tokens) / self.model_time_s

        if self.total_wall_time_s > 0 and self.source_nloc > 0:
            hours = self.total_wall_time_s / 3600.0
            self.migration_nloc_per_hour = self.source_nloc / hours


class MLXInferenceResult(BaseModel):
    """Structured result and token telemetry from a local MLX inference call."""
    invocation_id: str = Field(default_factory=lambda: f"mlx-{uuid.uuid4().hex[:12]}")
    request_timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    content: str
    model: str
    endpoint: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    duration_s: float = 0.0
    outcome: str = "SUCCESS"
    response_sha256: str = ""
    invocation_mode: str = "actual_mlx_inference"


class GenericHTTPModelProvider:
    """
    OpenAI-compatible HTTP inference provider targeting the frozen local MLX authority.
    Strictly enforces http://127.0.0.1:19801/v1 and rejects Ollama (11434) or cloud fallback.
    """

    def __init__(
        self,
        base_url: str = AUTHORIZED_MLX_BASE_URL,
        default_model: str = AUTHORIZED_MLX_MODEL,
        timeout: float = 120.0,
    ):
        self.base_url = self._validate_endpoint(base_url)
        self.default_model = self._validate_model(default_model)
        self.timeout = timeout

    @staticmethod
    def _validate_endpoint(base_url: str) -> str:
        cleaned = base_url.strip().rstrip("/")
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").lower()
        port = parsed.port

        if port in PROHIBITED_OLLAMA_PORTS or "ollama" in cleaned.lower():
            raise RuntimeError(
                "AutoForge frozen inference policy violation: Ollama endpoint is prohibited. "
                f"Expected authorized local MLX authority at {AUTHORIZED_MLX_BASE_URL}."
            )
        if host in PROHIBITED_CLOUD_HOSTS or host not in {"127.0.0.1", "localhost"}:
            raise RuntimeError(
                "AutoForge frozen inference policy violation: external/cloud inference is prohibited "
                f"(got host '{host}'). Expected {AUTHORIZED_MLX_BASE_URL}."
            )
        if port != 19801:
            raise RuntimeError(
                "AutoForge frozen inference policy violation: unapproved local port "
                f"{port}. Must target authorized MLX port 19801."
            )
        return cleaned

    @staticmethod
    def _validate_model(model: str) -> str:
        cleaned = (model or "").strip()
        if not cleaned or cleaned != AUTHORIZED_MLX_MODEL:
            raise RuntimeError(
                "AutoForge frozen inference policy violation: unapproved model "
                f"'{cleaned}'. Must use '{AUTHORIZED_MLX_MODEL}'."
            )
        return cleaned

    def health_check(self) -> Dict[str, Any]:
        """Verifies the local MLX authority server is reachable and serving models."""
        models_url = f"{self.base_url}/models" if self.base_url.endswith("/v1") else f"{self.base_url}/v1/models"
        try:
            resp = requests.get(models_url, timeout=min(self.timeout, 10.0))
        except requests.RequestException as exc:
            raise RuntimeError(
                f"Local MLX authority unreachable at {models_url}: {exc}"
            ) from exc
        if resp.status_code != 200:
            raise RuntimeError(
                f"Local MLX authority health check failed ({resp.status_code}): {resp.text}"
            )
        return resp.json()

    def invoke_with_telemetry(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> MLXInferenceResult:
        """Invokes the local MLX server and returns content + token/duration telemetry."""
        target_model = self._validate_model(model or self.default_model)
        endpoint = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else (f"{self.base_url}/chat/completions" if self.base_url.endswith("/v1") else f"{self.base_url}/v1/chat/completions")
        )

        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        t0 = time.perf_counter()
        inv_id = f"mlx-{uuid.uuid4().hex[:12]}"
        req_ts = datetime.now(timezone.utc).isoformat()
        try:
            resp = requests.post(
                endpoint,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"MLX inference call failed (connection error to {endpoint}): {exc}") from exc
        duration_s = time.perf_counter() - t0

        if resp.status_code != 200:
            raise RuntimeError(f"MLX inference call failed ({resp.status_code}): {resp.text}")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("MLX inference call returned empty choices.")

        content = choices[0].get("message", {}).get("content", "").strip()
        usage = data.get("usage", {}) or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
        completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens) or 0)

        return MLXInferenceResult(
            invocation_id=inv_id,
            request_timestamp=req_ts,
            content=content,
            model=data.get("model", target_model),
            endpoint=endpoint,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            duration_s=duration_s,
            outcome="SUCCESS",
            response_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            invocation_mode="actual_mlx_inference",
        )

    def invoke(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
    ) -> str:
        """Convenience wrapper returning only the generated text."""
        return self.invoke_with_telemetry(
            prompt=prompt,
            system=system,
            model=model,
            temperature=temperature,
        ).content


class MigrationTelemetryCollector:
    """
    Collects performance metrics and unit traces during execution.
    """

    def __init__(self, migration_id: str):
        self.migration_id = migration_id
        self.metrics = PerformanceMetrics()
        self.traces: List[MigrationUnitTrace] = []
        self.inference_events: List[Dict[str, Any]] = []
        self._start_time: float = time.perf_counter()

    def record_inference(
        self,
        result: MLXInferenceResult,
        unit_id: Optional[str] = None,
        purpose: str = "transform",
        execution_id: Optional[str] = None,
        stage: str = "EXECUTE",
        target_artifact: Optional[str] = None,
    ) -> None:
        """Records invocation-level correlation ID, tokens, duration, and artifact lineage."""
        self.metrics.model_calls += 1
        self.metrics.prompt_tokens += result.prompt_tokens
        self.metrics.completion_tokens += result.completion_tokens
        self.metrics.model_time_s += result.duration_s
        self.inference_events.append({
            "execution_id": execution_id,
            "migration_id": self.migration_id,
            "stage": stage,
            "invocation_id": result.invocation_id,
            "request_timestamp": result.request_timestamp,
            "unit_id": unit_id,
            "purpose": purpose,
            "endpoint": result.endpoint,
            "model": result.model,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "total_tokens": result.total_tokens,
            "duration_s": round(result.duration_s, 4),
            "outcome": result.outcome,
            "response_sha256": result.response_sha256,
            "target_artifact": target_artifact,
            "invocation_mode": result.invocation_mode,
        })

    def record_trace(
        self,
        unit_id: str,
        source_file: str,
        target_file: str,
        stage: str,
        status: str,
        duration_ms: float = 0.0,
        model_used: Optional[str] = None,
        attempts: int = 1,
        repair_attempts: int = 0,
        verification_verdict: str = "PENDING",
        error_message: Optional[str] = None,
    ) -> MigrationUnitTrace:
        trace = MigrationUnitTrace(
            migration_id=self.migration_id,
            unit_id=unit_id,
            source_file=source_file,
            target_file=target_file,
            stage=stage,
            status=status,
            duration_ms=duration_ms,
            model_used=model_used,
            attempts=attempts,
            repair_attempts=repair_attempts,
            verification_verdict=verification_verdict,
            error_message=mask_secrets(error_message) if error_message else None,
        )
        self.traces.append(trace)
        return trace

    def finalize(self) -> PerformanceMetrics:
        self.metrics.total_wall_time_s = time.perf_counter() - self._start_time
        self.metrics.calculate_rates()
        return self.metrics

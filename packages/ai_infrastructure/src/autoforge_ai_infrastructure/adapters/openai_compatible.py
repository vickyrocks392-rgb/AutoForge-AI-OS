"""
OpenAI-Compatible Provider Adapter for AI Infrastructure (Phase 17).

Connects AutoForge to any OpenAI-compatible API (vLLM, llama-server, LocalAI,
OpenAI, Groq, DeepSeek, Together, OpenRouter, etc.), integrating with Phase 15 SecretsManager.
"""

from __future__ import annotations

import asyncio
import hashlib
import http.client
import inspect
import json
import logging
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Union

from autoforge_events.cancellation import CancellationLookup
from autoforge_ai_infrastructure.adapters.base import (
    UNAVAILABLE,
    BaseProviderAdapter,
    extract_json_payload,
)
from autoforge_ai_infrastructure.errors import (
    ExecutionFailedError,
    ExecutionTimeoutError,
    ModelUnavailableError,
    ProviderUnavailableError,
)
from autoforge_ai_infrastructure.execution import ExecutionRequest, ExecutionTarget

logger = logging.getLogger(__name__)


class OpenAICompatibleProviderAdapter(BaseProviderAdapter):
    """
    Adapter for OpenAI-compatible HTTP endpoints.
    """

    def __init__(
        self,
        provider_id: str = "openai-compatible",
        base_url: str = "https://api.openai.com/v1",
        *,
        api_key: Optional[str] = None,
        api_key_resolver: Optional[Callable[[], Optional[str]]] = None,
        secrets_manager: Any = None,
        secret_name: Optional[str] = None,
        default_timeout_seconds: float = 60.0,
        model_tag_map: Optional[Dict[str, str]] = None,
        http_client: Optional[Callable[..., Any]] = None,
        telemetry_sink: Optional[Callable[[Dict[str, Any]], None]] = None,
        cancellation_lookup: Optional[CancellationLookup] = None,
    ) -> None:
        super().__init__(
            provider_id=provider_id,
            default_timeout_seconds=default_timeout_seconds,
            model_tag_map=model_tag_map,
        )
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._api_key_resolver = api_key_resolver
        self._secrets_manager = secrets_manager
        self._secret_name = secret_name
        self._http_client = http_client
        self._telemetry_sink = telemetry_sink
        self._cancellation_lookup = cancellation_lookup

    def set_cancellation_lookup(self, lookup: Optional[CancellationLookup]) -> None:
        """Attach a transient cooperative cancellation lookup callback."""
        self._cancellation_lookup = lookup

    def set_telemetry_sink(self, sink: Optional[Callable[[Dict[str, Any]], None]]) -> None:
        """Attach a telemetry sink for real inference call observations."""
        self._telemetry_sink = sink

    def _emit_telemetry(self, payload: Dict[str, Any]) -> None:
        if self._telemetry_sink is not None:
            try:
                self._telemetry_sink(payload)
            except Exception:
                pass

    @property
    def base_url(self) -> str:
        return self._base_url

    def _get_api_key(self) -> Optional[str]:
        """Retrieve API key securely via SecretsManager or resolver."""
        if self._secrets_manager and self._secret_name:
            try:
                # Resolve through SecretsManager if available
                from autoforge_security.models import Subject, SubjectType
                system_subject = Subject(
                    subject_id="system-model-adapter",
                    display_name="System Model Adapter",
                    subject_type=SubjectType.SERVICE,
                )
                secret = self._secrets_manager.get_secret(self._secret_name, system_subject)
                return secret.raw_value
            except Exception as e:
                logger.warning(f"Could not retrieve secret '{self._secret_name}' from SecretsManager: {e}")

        if self._api_key_resolver:
            return self._api_key_resolver()

        return self._api_key

    def _sync_request(
        self,
        endpoint: str,
        payload: Optional[dict[str, Any]] = None,
        timeout: float = 60.0,
        *,
        method: str = "POST",
    ) -> dict[str, Any]:
        """Synchronous HTTP request to OpenAI-compatible endpoint."""
        http_method = method.upper()
        if self._http_client is not None:
            try:
                params = inspect.signature(self._http_client).parameters
                accepts_method = "method" in params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
                )
            except (TypeError, ValueError):
                accepts_method = False
            if accepts_method:
                return self._http_client(
                    endpoint,
                    payload if payload is not None else {},
                    timeout,
                    method=http_method,
                )
            return self._http_client(
                endpoint,
                payload if payload is not None else {},
                timeout,
            )

        url = f"{self._base_url}{endpoint}"
        if http_method == "GET":
            data: Optional[bytes] = None
            headers: dict[str, str] = {}
        else:
            data = json.dumps(payload if payload is not None else {}).encode("utf-8")
            headers = {"Content-Type": "application/json"}

        key = self._get_api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"

        req = urllib.request.Request(url, data=data, headers=headers, method=http_method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                body = response.read().decode("utf-8")
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code in (401, 403):
                raise ExecutionFailedError(
                    f"Authentication error ({e.code}) against {self.provider_id}",
                    details={"provider_id": self.provider_id, "status_code": e.code},
                ) from e
            elif e.code == 404:
                raise ModelUnavailableError(
                    f"Model not found at {url}: {err_body}",
                    details={"provider_id": self.provider_id, "status_code": e.code},
                ) from e
            raise ExecutionFailedError(
                f"Provider {self.provider_id} returned HTTP {e.code}: {err_body}",
                details={"provider_id": self.provider_id, "status_code": e.code},
            ) from e
        except (urllib.error.URLError, ConnectionRefusedError, OSError) as e:
            raise ProviderUnavailableError(
                f"Provider endpoint {self._base_url} unreachable: {e}",
                details={"provider_id": self.provider_id, "error": str(e)},
            ) from e
        except TimeoutError as e:
            raise ExecutionTimeoutError(
                f"Request to {self.provider_id} timed out after {timeout}s",
                details={"provider_id": self.provider_id, "timeout": timeout},
            ) from e

    def _cancellable_streaming_request(
        self,
        endpoint: str,
        payload: dict[str, Any],
        timeout: float,
        cancel_tok: Any,
    ) -> dict[str, Any]:
        """Execute a streaming /chat/completions request that closes the TCP socket on cancel.

        Closing the socket causes mlx_lm.server to hit BrokenPipeError on its next
        SSE write, which triggers ctx.stop() -> ctx._should_stop = True and stops
        server-side token generation. All partial chunks are discarded on cancel.
        """
        url = f"{self._base_url}{endpoint}"
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        stream_payload = dict(payload)
        stream_payload["stream"] = True
        stream_payload.setdefault("stream_options", {"include_usage": True})
        body_bytes = json.dumps(stream_payload).encode("utf-8")

        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        key = self._get_api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"

        conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        conn = conn_cls(host, port, timeout=timeout)
        active_resp: list[Any] = []

        def _abort_socket() -> None:
            for r in active_resp:
                raw_sock = getattr(getattr(getattr(r, "fp", None), "raw", None), "_sock", None)
                if raw_sock is not None:
                    try:
                        raw_sock.shutdown(socket.SHUT_RDWR)
                    except Exception:
                        pass
                    try:
                        raw_sock.close()
                    except Exception:
                        pass
            sock = getattr(conn, "sock", None)
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    sock.close()
                except Exception:
                    pass

        unregister = None
        if hasattr(cancel_tok, "register_abort_callback"):
            unregister = cancel_tok.register_abort_callback(_abort_socket)

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls_acc: dict[int, dict[str, Any]] = {}
        finish_reason = ""
        model_name: str | None = None
        usage: dict[str, Any] = {}
        timings: dict[str, Any] = {}

        try:
            if getattr(cancel_tok, "is_cancelled", lambda: False)():
                raise ExecutionFailedError(
                    "Execution cancelled before MLX inference request",
                    details={"provider_id": self.provider_id, "cancelled": True, "partial_discarded": True},
                )

            conn.request("POST", path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            active_resp.append(resp)
            if resp.status >= 400:
                err_body = resp.read().decode("utf-8", errors="replace")
                if resp.status in (401, 403):
                    raise ExecutionFailedError(
                        f"Authentication error ({resp.status}) against {self.provider_id}",
                        details={"provider_id": self.provider_id, "status_code": resp.status},
                    )
                if resp.status == 404:
                    raise ModelUnavailableError(
                        f"Model not found at {url}: {err_body}",
                        details={"provider_id": self.provider_id, "status_code": resp.status},
                    )
                raise ExecutionFailedError(
                    f"Provider {self.provider_id} returned HTTP {resp.status}: {err_body}",
                    details={"provider_id": self.provider_id, "status_code": resp.status},
                )

            while True:
                if getattr(cancel_tok, "is_cancelled", lambda: False)():
                    _abort_socket()
                    raise ExecutionFailedError(
                        "Execution cancelled while MLX inference request was in-flight",
                        details={"provider_id": self.provider_id, "cancelled": True, "partial_discarded": True},
                    )
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if chunk.get("model"):
                    model_name = str(chunk["model"])
                if isinstance(chunk.get("usage"), dict):
                    usage = chunk["usage"]
                if isinstance(chunk.get("timings"), dict):
                    timings = chunk["timings"]
                choices = chunk.get("choices") or []
                if choices and isinstance(choices[0], dict):
                    c0 = choices[0]
                    if c0.get("finish_reason"):
                        finish_reason = str(c0["finish_reason"])
                    delta = c0.get("delta") or {}
                    if isinstance(delta, dict):
                        if delta.get("content") is not None:
                            content_parts.append(str(delta["content"]))
                        if delta.get("reasoning") is not None:
                            reasoning_parts.append(str(delta["reasoning"]))
                        for tc in delta.get("tool_calls") or []:
                            if isinstance(tc, dict):
                                idx = int(tc.get("index", 0))
                                entry = tool_calls_acc.setdefault(idx, {"id": tc.get("id", ""), "type": "function", "function": {"name": "", "arguments": ""}})
                                fn = tc.get("function") or {}
                                if fn.get("name"):
                                    entry["function"]["name"] += str(fn["name"])
                                if fn.get("arguments"):
                                    entry["function"]["arguments"] += str(fn["arguments"])

            if getattr(cancel_tok, "is_cancelled", lambda: False)():
                raise ExecutionFailedError(
                    "Execution cancelled while MLX inference request was in-flight",
                    details={"provider_id": self.provider_id, "cancelled": True, "partial_discarded": True},
                )

            message: dict[str, Any] = {"role": "assistant", "content": "".join(content_parts)}
            if tool_calls_acc:
                message["tool_calls"] = [tool_calls_acc[k] for k in sorted(tool_calls_acc)]
            result: dict[str, Any] = {
                "model": model_name or stream_payload.get("model"),
                "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
                "usage": usage,
            }
            if timings:
                result["timings"] = timings
            if reasoning_parts:
                result["reasoning"] = "".join(reasoning_parts)
            return result
        except ExecutionFailedError:
            raise
        except (OSError, http.client.HTTPException, AttributeError, ValueError) as e:
            if getattr(cancel_tok, "is_cancelled", lambda: False)():
                raise ExecutionFailedError(
                    "Execution cancelled while MLX inference request was in-flight",
                    details={"provider_id": self.provider_id, "cancelled": True, "partial_discarded": True},
                ) from e
            if isinstance(e, TimeoutError) or isinstance(e, socket.timeout):
                raise ExecutionTimeoutError(
                    f"Request to {self.provider_id} timed out after {timeout}s",
                    details={"provider_id": self.provider_id, "timeout": timeout},
                ) from e
            raise ProviderUnavailableError(
                f"Provider endpoint {self._base_url} unreachable: {e}",
                details={"provider_id": self.provider_id, "error": str(e)},
            ) from e
        finally:
            if unregister is not None:
                try:
                    unregister()
                except Exception:
                    pass
            try:
                conn.close()
            except Exception:
                pass

    async def check_health(self, timeout: float = 5.0) -> bool:
        """Provider-neutral liveness probe.

        Asks the endpoint for its model list rather than calling a
        vendor-specific health route, so the same probe works against llama.cpp
        ``llama-server``, MLX, vLLM and hosted OpenAI-compatible gateways.
        Returns False instead of raising: this is a probe, not an execution.
        """
        try:
            models = await self.list_installed_models(timeout=timeout)
        except Exception:
            return False
        return bool(models)

    async def list_installed_models(self, timeout: float = 10.0) -> list[str]:
        """Model identifiers this endpoint advertises.

        Provider-neutral: reads the standard ``/models`` listing via ``GET``.
        Returns an empty list when the endpoint is unreachable or returns a
        malformed payload rather than raising, so callers can use it as a soft
        capability probe.
        """
        try:
            body = await asyncio.to_thread(
                self._sync_request, "/models", None, timeout, method="GET"
            )
        except Exception:
            return []
        if not isinstance(body, dict):
            return []
        data = body.get("data") or body.get("models") or []
        if not isinstance(data, list):
            return []
        names: list[str] = []
        for entry in data:
            if isinstance(entry, dict):
                name = entry.get("id") or entry.get("name") or entry.get("model")
                if name:
                    names.append(str(name))
        return names

    async def execute(
        self,
        request: ExecutionRequest,
        target: ExecutionTarget,
    ) -> dict[str, Any]:
        resolved_tag = self.resolve_model_tag(target.model_id)
        timeout = request.timeout_seconds or self._default_timeout_seconds
        messages = self.normalize_messages(request)

        params = dict(request.parameters or {})
        payload: dict[str, Any] = {
            "model": resolved_tag,
            "messages": messages,
            "stream": False,
        }

        if "temperature" in params:
            payload["temperature"] = float(params["temperature"])
        if "max_tokens" in params:
            payload["max_tokens"] = int(params["max_tokens"])
        elif "max_output_tokens" in params:
            payload["max_tokens"] = int(params["max_output_tokens"])
        if "top_p" in params:
            payload["top_p"] = float(params["top_p"])

        tools = request.payload.get("tools") or params.get("tools")
        if tools:
            payload["tools"] = tools
            tool_choice = request.payload.get("tool_choice") or params.get("tool_choice")
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice

        # Structured output format
        structured_requested = (
            params.get("structured_output")
            or params.get("response_format") == "json"
            or request.payload.get("format") == "json"
            or request.payload.get("structured_output")
        )
        if structured_requested:
            payload["response_format"] = {"type": "json_object"}

        invocation_id = f"mlx-{uuid.uuid4().hex[:12]}"
        exec_id = params.get("execution_id") or (request.payload or {}).get("execution_id")
        task_id = params.get("task_id") or (request.payload or {}).get("task_id")
        proj_id = params.get("project_id") or (request.payload or {}).get("project_id")
        corr_id = params.get("correlation_id") or (request.payload or {}).get("correlation_id")
        stage = params.get("stage") or (request.payload or {}).get("stage")
        cancel_tok = None
        if self._cancellation_lookup is not None:
            try:
                cancel_tok = self._cancellation_lookup(
                    str(exec_id or task_id) if (exec_id or task_id) else None,
                    str(proj_id) if proj_id else None,
                )
            except Exception:
                cancel_tok = None
        if cancel_tok is None:
            cancel_tok = params.get("cancellation_token") or (request.payload or {}).get("cancellation_token")

        if cancel_tok is not None and getattr(cancel_tok, "is_cancelled", lambda: False)():
            if hasattr(cancel_tok, "acknowledge"):
                cancel_tok.acknowledge()
            raise ExecutionFailedError(
                "Execution cancelled before MLX inference request",
                details={"provider_id": self.provider_id, "cancelled": True},
            )

        self._emit_telemetry({
            "telemetry_kind": "mlx_inference",
            "phase": "started",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "invocation_id": invocation_id,
            "execution_id": str(exec_id) if exec_id else None,
            "project_id": str(proj_id) if proj_id else None,
            "correlation_id": str(corr_id) if corr_id else None,
            "stage": stage,
            "provider_id": self.provider_id,
            "model": resolved_tag,
            "endpoint": self._base_url,
            "outcome": "started",
        })

        start_time = time.perf_counter()
        try:
            if cancel_tok is not None and self._http_client is None:
                raw_response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._cancellable_streaming_request,
                        "/chat/completions",
                        payload,
                        timeout,
                        cancel_tok,
                    ),
                    timeout=timeout,
                )
            elif cancel_tok is not None and self._http_client is not None:
                req_task = asyncio.create_task(
                    asyncio.to_thread(self._sync_request, "/chat/completions", payload, timeout)
                )
                loop = asyncio.get_running_loop()
                cancel_event = asyncio.Event()
                unregister = None
                if hasattr(cancel_tok, "register_abort_callback"):
                    unregister = cancel_tok.register_abort_callback(
                        lambda: loop.call_soon_threadsafe(cancel_event.set)
                    )

                async def _watch_cancel() -> None:
                    while not cancel_event.is_set():
                        if getattr(cancel_tok, "is_cancelled", lambda: False)():
                            cancel_event.set()
                            break
                        await asyncio.sleep(0.01)

                watch_task = asyncio.create_task(_watch_cancel())
                try:
                    done, _ = await asyncio.wait(
                        {req_task, watch_task},
                        timeout=timeout,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if not done:
                        req_task.cancel()
                        watch_task.cancel()
                        raise asyncio.TimeoutError()
                    if watch_task in done or getattr(cancel_tok, "is_cancelled", lambda: False)():
                        req_task.cancel()
                        raise ExecutionFailedError(
                            "Execution cancelled while MLX inference request was in-flight",
                            details={"provider_id": self.provider_id, "cancelled": True, "partial_discarded": True},
                        )
                    watch_task.cancel()
                    raw_response = req_task.result()
                finally:
                    if unregister is not None:
                        try:
                            unregister()
                        except Exception:
                            pass
            else:
                raw_response = await asyncio.wait_for(
                    asyncio.to_thread(self._sync_request, "/chat/completions", payload, timeout),
                    timeout=timeout,
                )
        except asyncio.TimeoutError as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._emit_telemetry({
                "telemetry_kind": "mlx_inference",
                "phase": "failed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "invocation_id": invocation_id,
                "execution_id": str(exec_id) if exec_id else None,
                "project_id": str(proj_id) if proj_id else None,
                "correlation_id": str(corr_id) if corr_id else None,
                "stage": stage,
                "provider_id": self.provider_id,
                "model": resolved_tag,
                "endpoint": self._base_url,
                "outcome": "timeout",
                "http_status": None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "duration_ms": round(duration_ms, 2),
                "error": f"Timed out after {timeout}s",
            })
            raise ExecutionTimeoutError(
                f"Execution for model '{target.model_id}' timed out after {timeout}s",
                details={"model_id": target.model_id, "provider_id": self.provider_id, "timeout": timeout},
            ) from e
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            details = getattr(e, "details", None) or {}
            status_code = details.get("status_code") if isinstance(details, dict) else None
            self._emit_telemetry({
                "telemetry_kind": "mlx_inference",
                "phase": "failed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "invocation_id": invocation_id,
                "execution_id": str(exec_id) if exec_id else None,
                "project_id": str(proj_id) if proj_id else None,
                "correlation_id": str(corr_id) if corr_id else None,
                "stage": stage,
                "provider_id": self.provider_id,
                "model": resolved_tag,
                "endpoint": self._base_url,
                "outcome": "failed",
                "http_status": int(status_code) if isinstance(status_code, int) else None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "duration_ms": round(duration_ms, 2),
                "error": str(e)[:300],
            })
            raise

        duration_ms = (time.perf_counter() - start_time) * 1000.0

        # If cancelled while in-flight urlopen() was running, discard late response without emitting completion
        if cancel_tok is not None and getattr(cancel_tok, "is_cancelled", lambda: False)():
            if hasattr(cancel_tok, "acknowledge"):
                cancel_tok.acknowledge()
            self._emit_telemetry({
                "telemetry_kind": "mlx_inference",
                "phase": "failed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "invocation_id": invocation_id,
                "execution_id": str(exec_id) if exec_id else None,
                "project_id": str(proj_id) if proj_id else None,
                "correlation_id": str(corr_id) if corr_id else None,
                "stage": stage,
                "provider_id": self.provider_id,
                "model": resolved_tag,
                "endpoint": self._base_url,
                "outcome": "cancelled_in_flight",
                "http_status": None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "duration_ms": round(duration_ms, 2),
                "error": "Cancelled while in-flight HTTP request",
            })
            raise ExecutionFailedError(
                "Execution cancelled while MLX inference request was in-flight",
                details={"provider_id": self.provider_id, "cancelled": True},
            )

        # Extract content and optional native tool_calls
        choices = raw_response.get("choices", [])
        content = ""
        finish_reason = ""
        tool_calls: list[dict[str, Any]] = []
        if choices and isinstance(choices[0], dict):
            first_choice = choices[0]
            msg_obj = first_choice.get("message") or {}
            raw_content = msg_obj.get("content")
            content = str(raw_content) if raw_content is not None else ""
            raw_tool_calls = msg_obj.get("tool_calls")
            if isinstance(raw_tool_calls, list):
                tool_calls = [tc for tc in raw_tool_calls if isinstance(tc, dict)]
            finish_reason = str(first_choice.get("finish_reason", ""))

        # Token accounting
        usage = raw_response.get("usage") or {}
        input_tokens = usage.get("prompt_tokens", UNAVAILABLE)
        output_tokens = usage.get("completion_tokens", UNAVAILABLE)
        total_tokens = usage.get("total_tokens", UNAVAILABLE)

        response_hash = hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()[:16] if content else None
        self._emit_telemetry({
            "telemetry_kind": "mlx_inference",
            "phase": "completed",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "invocation_id": invocation_id,
            "execution_id": str(exec_id) if exec_id else None,
            "project_id": str(proj_id) if proj_id else None,
            "correlation_id": str(corr_id) if corr_id else None,
            "stage": stage,
            "provider_id": self.provider_id,
            "model": raw_response.get("model") or resolved_tag,
            "endpoint": self._base_url,
            "outcome": "completed",
            "http_status": 200 if self._http_client is None else raw_response.get("http_status"),
            "prompt_tokens": int(input_tokens) if isinstance(input_tokens, int) else None,
            "completion_tokens": int(output_tokens) if isinstance(output_tokens, int) else None,
            "total_tokens": int(total_tokens) if isinstance(total_tokens, int) else None,
            "duration_ms": round(duration_ms, 2),
            "response_hash": response_hash,
        })

        tokens_per_sec: Union[float, str] = UNAVAILABLE
        if isinstance(output_tokens, (int, float)) and duration_ms > 0:
            tokens_per_sec = round((output_tokens / (duration_ms / 1000.0)), 2)

        parsed_json = extract_json_payload(content) if structured_requested else None

        # Prompt-processing (prefill) accounting. llama.cpp and several other
        # OpenAI-compatible servers return a ``timings`` block that separates
        # prompt evaluation from token generation. Surfacing it here is what
        # makes prompt-processing cost measurable through the provider
        # abstraction instead of only inside one runtime. It is optional: a
        # server that omits it simply reports UNAVAILABLE, and nothing else in
        # the contract changes. Purely additive — no consumer depends on it.
        timings = raw_response.get("timings") or {}
        prompt_ms = timings.get("prompt_ms")
        predicted_ms = timings.get("predicted_ms")
        prompt_eval_ms = float(prompt_ms) if isinstance(prompt_ms, (int, float)) else UNAVAILABLE
        generation_ms = (
            float(predicted_ms) if isinstance(predicted_ms, (int, float)) else UNAVAILABLE
        )

        output: dict[str, Any] = {
            "content": content,
            "model_id": target.model_id,
            "provider_id": self.provider_id,
            "resolved_tag": resolved_tag,
            "finish_reason": finish_reason,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "tokens_per_second": tokens_per_sec,
            "tokens": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "tokens_per_second": tokens_per_sec,
            },
            "duration_ms": duration_ms,
            # Prompt-processing vs. generation split, when the server reports it.
            "prompt_eval_ms": prompt_eval_ms,
            "generation_ms": generation_ms,
            "raw": raw_response,
        }
        if tool_calls:
            output["tool_calls"] = tool_calls

        if parsed_json is not None:
            output["structured_output"] = parsed_json
            if isinstance(parsed_json, dict):
                for k, v in parsed_json.items():
                    if k not in output:
                        output[k] = v
        elif structured_requested and content:
            fallback_parsed = extract_json_payload(content)
            if fallback_parsed is not None:
                output["structured_output"] = fallback_parsed
                if isinstance(fallback_parsed, dict):
                    for k, v in fallback_parsed.items():
                        if k not in output:
                            output[k] = v

        if "plan" not in output and content:
            output["plan"] = content

        return output

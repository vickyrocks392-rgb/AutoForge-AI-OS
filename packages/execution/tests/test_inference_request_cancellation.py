"""Targeted tests for actual inference request cancellation (Fix 1)."""

from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
import uuid

import pytest

from autoforge_ai_infrastructure.adapters.openai_compatible import (
    OpenAICompatibleProviderAdapter,
)
from autoforge_ai_infrastructure.errors import ExecutionFailedError
from autoforge_ai_infrastructure.execution import ExecutionRequest, ExecutionTarget
from autoforge_execution.context import ExecutionContext
from autoforge_execution.dependency_graph import DependencyType, ExecutionDependencyGraph
from autoforge_execution.invalidation import (
    InFlightCancellationToken,
    InvalidationCoordinator,
)


class _StubStreamingServer:
    """Local HTTP SSE server that records server-side stream aborts on socket close."""

    def __init__(self) -> None:
        self.server_aborted_events: dict[str, threading.Event] = {}
        self.server_completed_events: dict[str, threading.Event] = {}
        self.partial_tokens_sent: dict[str, int] = {}
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                req_tag = "default"
                for msg in body.get("messages", []):
                    if "TAG:" in str(msg.get("content", "")):
                        req_tag = str(msg["content"]).split("TAG:", 1)[1].strip()
                        break

                aborted_ev = outer.server_aborted_events.setdefault(req_tag, threading.Event())
                completed_ev = outer.server_completed_events.setdefault(req_tag, threading.Event())
                outer.partial_tokens_sent[req_tag] = 0

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                try:
                    for i in range(40):
                        chunk = {
                            "model": "test-mlx",
                            "choices": [{"index": 0, "delta": {"content": f"tok{i} "}, "finish_reason": None}],
                        }
                        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        outer.partial_tokens_sent[req_tag] += 1
                        time.sleep(0.025)
                    done_chunk = {
                        "model": "test-mlx",
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 5, "completion_tokens": 40, "total_tokens": 45},
                    }
                    self.wfile.write(f"data: {json.dumps(done_chunk)}\n\n".encode("utf-8"))
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    completed_ev.set()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    aborted_ev.set()

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


class TestInferenceRequestCancellation:
    @pytest.mark.asyncio
    async def test_affected_request_cancelled_unaffected_continues_and_partial_discarded(self):
        srv = _StubStreamingServer()
        try:
            graph = ExecutionDependencyGraph()
            graph.record_dependency(
                source_entity="assumption:auth_v1",
                dependent_entity="task:affected_worker",
                dependency_type=DependencyType.RECEIVES_ASSUMPTION,
            )
            graph.record_dependency(
                source_entity="assumption:unrelated_v1",
                dependent_entity="task:unaffected_worker",
                dependency_type=DependencyType.RECEIVES_ASSUMPTION,
            )

            coord = InvalidationCoordinator(graph)
            ctx_aff = ExecutionContext(task_id="affected_worker", task_name="Affected", execution_id="exec-aff")
            ctx_unaff = ExecutionContext(task_id="unaffected_worker", task_name="Unaffected", execution_id="exec-unaff")

            coord.register_in_flight("affected_worker", "w_aff", ctx_aff)
            coord.register_in_flight("unaffected_worker", "w_unaff", ctx_unaff)

            adapter = OpenAICompatibleProviderAdapter("local-m1", base_url=srv.base_url)
            adapter.set_cancellation_lookup(coord.build_cancellation_lookup())

            target = ExecutionTarget(model_id="test-mlx", provider_id="local-m1")
            req_aff = ExecutionRequest(
                payload={"prompt": "TAG:aff"},
                parameters={"execution_id": "exec-aff", "stage": "IMPLEMENT"},
            )
            req_unaff = ExecutionRequest(
                payload={"prompt": "TAG:unaff"},
                parameters={"execution_id": "exec-unaff", "stage": "IMPLEMENT"},
            )

            task_aff = asyncio.create_task(adapter.execute(req_aff, target))
            task_unaff = asyncio.create_task(adapter.execute(req_unaff, target))

            # Wait until both streams have emitted at least one token
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if srv.partial_tokens_sent.get("aff", 0) >= 2 and srv.partial_tokens_sent.get("unaff", 0) >= 2:
                    break
                await asyncio.sleep(0.02)

            # Invalidate ONLY assumption:auth_v1
            coord.invalidate_entity("assumption:auth_v1", reason="auth protocol changed")

            with pytest.raises(ExecutionFailedError) as exc_info:
                await task_aff
            assert exc_info.value.details.get("cancelled") is True
            assert exc_info.value.details.get("partial_discarded") is True

            # Server socket closed for affected request (generation stopped early, < 40 tokens)
            assert srv.server_aborted_events["aff"].wait(timeout=2.0)
            assert srv.partial_tokens_sent["aff"] < 40

            # Unaffected request completed normally with full 40 tokens
            res_unaff = await task_unaff
            assert res_unaff["finish_reason"] == "stop"
            assert "tok39" in res_unaff["content"]
            assert srv.server_completed_events["unaff"].is_set()

            # Cleanup & unregistration
            coord.unregister_in_flight("affected_worker")
            coord.unregister_in_flight("unaffected_worker")
            assert coord.get_in_flight_handle("affected_worker") is None
            assert coord.get_cancellation_token(execution_id="exec-aff") is None
        finally:
            srv.close()

    def test_repeated_cancellation_is_idempotent(self):
        tok = InFlightCancellationToken()
        calls: list[int] = []
        tok.register_abort_callback(lambda: calls.append(1))
        assert tok.cancel("first") is True
        assert tok.cancel("second") is False
        assert tok.is_cancelled() is True
        assert tok.reason == "first"
        assert calls == [1]

    @pytest.mark.asyncio
    async def test_cancellation_racing_with_normal_completion_discards_output(self):
        tok = InFlightCancellationToken()

        def _fake_http(endpoint, payload, timeout):
            # Cancel token right as response is about to return
            tok.cancel("race_cancel")
            return {
                "model": "test-mlx",
                "choices": [{"message": {"content": "should be discarded"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5},
            }

        adapter = OpenAICompatibleProviderAdapter("local-m1", base_url="http://127.0.0.1:1/v1", http_client=_fake_http)
        adapter.set_cancellation_lookup(lambda exec_id, proj_id: tok)

        req = ExecutionRequest(payload={"prompt": "hi"}, parameters={"execution_id": "exec-race"})
        target = ExecutionTarget(model_id="test-mlx", provider_id="local-m1")

        with pytest.raises(ExecutionFailedError) as exc_info:
            await adapter.execute(req, target)
        assert exc_info.value.details.get("cancelled") is True

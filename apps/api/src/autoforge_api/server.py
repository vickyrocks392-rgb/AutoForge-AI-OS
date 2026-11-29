"""
HTTP & ASGI Server for AutoForge AI OS Product Experience (Phase 21 M1b).

Replaces the synchronous single-threaded HTTPServer with FastAPI + Uvicorn ASGI,
preserving all existing REST routes, ApiAuthenticator (SHC-02), and
create_server() backward compatibility for existing test suites.

Adds:
- Native async POST /api/intent/execute (202 Accepted, or ?wait=true)
- GET /api/executions/{execution_id}/snapshot (single-source UiEventStore)
- GET /api/events/stream (authenticated SSE with explicit cursor_mode & backpressure)
- POST /api/executions/{execution_id}/{cancel,pause,resume}
- GET /api/artifacts/{project_id}/content (path-confined text/JSON for sandboxed srcdoc)
- Host/Origin validation, 10 MB body limit, 11-directive CSP, zero wildcard CORS.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import socket
import threading
import time
import urllib.parse
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse

from autoforge_api.auth import ApiAuthError, ApiAuthenticator, AuthenticatedCaller
from autoforge_api.event_journal import UiEventEnvelope
from autoforge_api.models import (
    CapabilityExecutionRequest,
    HITLDecisionRequest,
    IntentAnalysisRequest,
    IntentExecutionRequest,
    ModelCreateOrUpdateRequest,
    NodeCreateOrUpdateRequest,
    ProjectCreateRequest,
    ProjectUploadRequest,
    WorkspaceMode,
)
from autoforge_api.redaction import redact_secrets
from autoforge_api.service import AutoForgeApiService

logger = logging.getLogger("autoforge.api.server")

MAX_REQUEST_BODY_BYTES = 10 * 1024 * 1024  # 10 MB
SSE_SUBSCRIBER_QUEUE_MAXSIZE = 1000
SSE_KEEPALIVE_SECONDS = 15.0


@dataclass
class _SseSubscriber:
    sub_id: str
    cursor_mode: str
    execution_id: Optional[str]
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[Optional[UiEventEnvelope]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=SSE_SUBSCRIBER_QUEUE_MAXSIZE)
    )
    overflow_flag: bool = False
    closed: bool = False
    resync_event: asyncio.Event = field(default_factory=asyncio.Event)
    degraded_queue: asyncio.Queue[Dict[str, Any]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=32)
    )


class _SseBroker:
    """Thread-safe fan-out broker from UiEventStore post-commit to SSE subscribers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: Dict[str, _SseSubscriber] = {}

    def register(self, sub: _SseSubscriber) -> None:
        with self._lock:
            self._subscribers[sub.sub_id] = sub

    def unregister(self, sub_id: str) -> None:
        with self._lock:
            sub = self._subscribers.pop(sub_id, None)
            if sub is not None:
                sub.closed = True

    def on_commit(self, envelope: UiEventEnvelope) -> None:
        with self._lock:
            subs = list(self._subscribers.values())
        for sub in subs:
            if sub.closed or sub.overflow_flag:
                continue
            if sub.cursor_mode == "execution" and sub.execution_id != envelope.execution_id:
                continue
            try:
                sub.loop.call_soon_threadsafe(self._enqueue_on_loop, sub, envelope)
            except RuntimeError:
                pass

    def on_degraded(self, alert: Dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subscribers.values())
        for sub in subs:
            if sub.closed:
                continue
            try:
                sub.loop.call_soon_threadsafe(self._enqueue_degraded_on_loop, sub, alert)
            except RuntimeError:
                pass

    @staticmethod
    def _enqueue_on_loop(sub: _SseSubscriber, envelope: UiEventEnvelope) -> None:
        if sub.closed or sub.overflow_flag:
            return
        try:
            sub.queue.put_nowait(envelope)
        except asyncio.QueueFull:
            sub.overflow_flag = True
            while not sub.queue.empty():
                try:
                    sub.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            sub.resync_event.set()

    @staticmethod
    def _enqueue_degraded_on_loop(sub: _SseSubscriber, alert: Dict[str, Any]) -> None:
        if sub.closed:
            return
        try:
            sub.degraded_queue.put_nowait(alert)
        except asyncio.QueueFull:
            pass

    def shutdown(self) -> None:
        with self._lock:
            subs = list(self._subscribers.values())
            self._subscribers.clear()
        for sub in subs:
            sub.closed = True
            try:
                sub.loop.call_soon_threadsafe(sub.resync_event.set)
            except RuntimeError:
                pass


def _build_csp_header(port: int) -> str:
    return (
        f"default-src 'self'; "
        f"script-src 'self'; "
        f"style-src 'self'; "
        f"img-src 'self' data:; "
        f"font-src 'self'; "
        f"connect-src 'self' http://127.0.0.1:{port} http://localhost:{port}; "
        f"frame-src 'self'; "
        f"frame-ancestors 'none'; "
        f"form-action 'self'; "
        f"base-uri 'self'; "
        f"object-src 'none'"
    )


def _extract_project_id(path: str, query: Optional[Dict[str, List[str]]] = None) -> Optional[str]:
    """Extract a project_id from URL path or query parameters for IDOR checks."""
    parts = [urllib.parse.unquote(p) for p in path.strip("/").split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "projects":
        candidate = parts[2]
        if candidate not in {"output", "upload"}:
            return candidate
    if query and query.get("project_id"):
        return urllib.parse.unquote(str(query["project_id"][0]))
    return None


def _is_allowed_host(host_header: str) -> bool:
    if not host_header:
        return True
    hostname = host_header.split(":", 1)[0].strip().lower()
    return hostname in {"127.0.0.1", "localhost", "testserver", "::1", "[::1]"}


def _is_allowed_origin(origin_header: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(origin_header)
        return parsed.scheme in {"http", "https"} and (parsed.hostname or "").lower() in {
            "127.0.0.1",
            "localhost",
            "testserver",
        }
    except Exception:
        return False


def create_app(
    service: Optional[AutoForgeApiService] = None,
    web_dir: Optional[str] = None,
    authenticator: Optional[ApiAuthenticator] = None,
    host: str = "127.0.0.1",
    port: int = 8787,
) -> FastAPI:
    """Create the production ASGI FastAPI application."""
    svc = service or AutoForgeApiService()
    resolved_web_dir = Path(
        web_dir or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "web", "public"))
    )

    auth = authenticator
    if auth is None:
        from autoforge_security.engine import SecurityPlatform

        auth = ApiAuthenticator(security_platform=SecurityPlatform())

    broker = _SseBroker()
    svc.event_store.set_callbacks(
        on_commit=broker.on_commit,
        on_degraded=broker.on_degraded,
        on_critical_failure=svc._on_critical_journal_failure,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            broker.shutdown()
            for eid in svc.task_registry.active_execution_ids():
                try:
                    await svc.cancel_execution_async(eid, reason="server_shutdown", cooperative_timeout=3.0)
                except Exception:
                    pass
            svc.event_sequencer.stop()
            svc.event_store.drain_and_close(timeout=3.0)
            for pid in list(getattr(svc.runtime_manager, "_processes", {}).keys()):
                try:
                    svc.runtime_manager.stop(pid)
                except Exception:
                    pass

    app = FastAPI(title="AutoForge AI OS API", lifespan=lifespan)
    app.state.service = svc
    app.state.authenticator = auth
    app.state.broker = broker
    app.state.web_dir = resolved_web_dir

    @app.middleware("http")
    async def security_and_csp_middleware(request: Request, call_next: Any) -> Response:
        # 1. Host header validation (DNS rebinding protection)
        host_hdr = request.headers.get("host", "")
        if host_hdr and not _is_allowed_host(host_hdr):
            return JSONResponse(status_code=403, content={"error": "Forbidden: invalid Host header"})

        # 2. Origin header validation on mutating methods and SSE stream
        origin_hdr = request.headers.get("origin")
        if origin_hdr and (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            or request.url.path == "/api/events/stream"
        ):
            if not _is_allowed_origin(origin_hdr):
                return JSONResponse(status_code=403, content={"error": "Forbidden: untrusted Origin"})

        # 3. Request body size limit (10 MB)
        content_len = request.headers.get("content-length")
        if content_len:
            try:
                if int(content_len) > MAX_REQUEST_BODY_BYTES:
                    return JSONResponse(status_code=413, content={"error": "Payload Too Large (max 10 MB)"})
            except ValueError:
                return JSONResponse(status_code=400, content={"error": "Invalid Content-Length"})

        response = await call_next(request)

        # Remove any wildcard CORS and enforce strict 11-directive CSP on HTML responses
        if "access-control-allow-origin" in response.headers:
            del response.headers["access-control-allow-origin"]
        content_type = response.headers.get("content-type", "")
        if "text/html" in content_type or request.url.path == "/":
            req_port = port or (request.url.port or 8787)
            response.headers["Content-Security-Policy"] = _build_csp_header(req_port)
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
        return response

    def _authenticate(request: Request) -> AuthenticatedCaller:
        return auth.authenticate(request.headers)

    def _auth_project(caller: AuthenticatedCaller, project_id: Optional[str]) -> None:
        auth.authorize_project(caller, project_id)

    def _error_response(exc: Exception) -> JSONResponse:
        if isinstance(exc, ApiAuthError):
            return JSONResponse(status_code=exc.status, content={"error": redact_secrets(exc.message)})
        if isinstance(exc, KeyError):
            return JSONResponse(status_code=404, content={"error": redact_secrets(str(exc))})
        if isinstance(exc, FileNotFoundError):
            return JSONResponse(status_code=404, content={"error": redact_secrets(str(exc))})
        if isinstance(exc, ValueError):
            return JSONResponse(status_code=400, content={"error": redact_secrets(str(exc))})
        return JSONResponse(status_code=500, content={"error": redact_secrets(str(exc))})

    def _serialize(obj: Any) -> Any:
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
        if isinstance(obj, list):
            return [_serialize(x) for x in obj]
        return obj

    async def _run_sync(fn: Any, *args: Any, **kwargs: Any) -> Any:
        if inspect.iscoroutinefunction(fn):
            return await fn(*args, **kwargs)
        res = await asyncio.to_thread(fn, *args, **kwargs)
        if inspect.isawaitable(res):
            return await res
        return res

    # ── Phase 21 Event-Driven, Snapshot, SSE & Control Endpoints ──────────

    @app.get("/api/executions/{execution_id}/snapshot")
    async def get_execution_snapshot(execution_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            snap = await _run_sync(svc.get_execution_snapshot, execution_id)
            if snap.get("project_id"):
                _auth_project(caller, str(snap["project_id"]))
            return JSONResponse(status_code=200, content=redact_secrets(snap))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/events/stream")
    async def stream_events(
        request: Request,
        execution_id: Optional[str] = Query(default=None),
        cursor_mode: Optional[str] = Query(default=None),
        after_cursor: Optional[int] = Query(default=None),
        after_seq: Optional[int] = Query(default=None),
    ) -> Response:
        try:
            caller = _authenticate(request)
            if execution_id:
                entry = svc.task_registry.get(execution_id)
                if entry is not None:
                    _auth_project(caller, str(entry.project_uuid))
        except Exception as exc:
            return _error_response(exc)

        # Resolve cursor_mode strictly (never silently confuse global vs execution)
        if after_seq is not None and cursor_mode == "execution":
            return JSONResponse(
                status_code=400,
                content={"error": "after_seq is strictly for global mode; use after_cursor with cursor_mode=execution"},
            )

        effective_mode = cursor_mode or ("execution" if execution_id else "global")
        if effective_mode not in {"global", "execution"}:
            return JSONResponse(status_code=400, content={"error": "cursor_mode must be 'global' or 'execution'"})
        if effective_mode == "execution" and not execution_id:
            return JSONResponse(status_code=400, content={"error": "execution_id is required when cursor_mode=execution"})

        cursor_val = 0
        if after_seq is not None:
            cursor_val = max(0, int(after_seq))
        elif after_cursor is not None:
            cursor_val = max(0, int(after_cursor))

        last_event_id = request.headers.get("last-event-id")
        if last_event_id:
            raw_id = last_event_id.strip()
            if ":" in raw_id:
                prefix, num_str = raw_id.split(":", 1)
                expected_prefix = "exec" if effective_mode == "execution" else "global"
                if prefix != expected_prefix:
                    return JSONResponse(
                        status_code=400,
                        content={"error": f"Last-Event-ID prefix '{prefix}' does not match cursor_mode='{effective_mode}'"},
                    )
                try:
                    cursor_val = max(0, int(num_str))
                except ValueError:
                    return JSONResponse(status_code=400, content={"error": "Invalid Last-Event-ID cursor"})
            else:
                if effective_mode == "execution":
                    return JSONResponse(
                        status_code=400,
                        content={"error": "Execution mode requires 'exec:<n>' Last-Event-ID"},
                    )
                try:
                    cursor_val = max(0, int(raw_id))
                except ValueError:
                    return JSONResponse(status_code=400, content={"error": "Invalid Last-Event-ID cursor"})

        loop = asyncio.get_running_loop()
        sub = _SseSubscriber(
            sub_id=f"sse-{id(request)}-{time.monotonic_ns()}",
            cursor_mode=effective_mode,
            execution_id=execution_id,
            loop=loop,
        )
        broker.register(sub)

        async def event_generator() -> AsyncIterator[bytes]:
            try:
                replay = await _run_sync(
                    svc.event_store.query_replay,
                    cursor_mode=effective_mode,
                    after_cursor=cursor_val,
                    execution_id=execution_id,
                )
                if replay.get("resync_required"):
                    payload = json.dumps({
                        "reason": replay.get("reason"),
                        "min_seq": replay.get("min_seq"),
                        "max_seq": replay.get("max_seq"),
                        "snapshot_required": True,
                    })
                    yield f"event: resync_required\ndata: {payload}\n\n".encode("utf-8")
                    return

                health = svc.event_store.get_health_status()
                if health.get("observability_degraded"):
                    deg_payload = json.dumps({
                        "observability_degraded": True,
                        "missing_event_count": health.get("missing_event_count", 0),
                        "last_persistence_error": health.get("last_persistence_error"),
                    })
                    yield f"event: observability_degraded\ndata: {deg_payload}\n\n".encode("utf-8")

                last_sent = cursor_val
                for env in replay.get("events", []):
                    c_num = env.exec_seq if effective_mode == "execution" else env.seq
                    if c_num <= last_sent:
                        continue
                    last_sent = c_num
                    sse_id = f"exec:{c_num}" if effective_mode == "execution" else f"global:{c_num}"
                    yield f"id: {sse_id}\nevent: ui_event\ndata: {json.dumps(env.to_dict())}\n\n".encode("utf-8")

                while not sub.closed:
                    if await request.is_disconnected():
                        break
                    if sub.overflow_flag or sub.resync_event.is_set():
                        payload = json.dumps({"reason": "slow_consumer", "snapshot_required": True})
                        yield f"event: resync_required\ndata: {payload}\n\n".encode("utf-8")
                        break

                    # Drain any degraded alerts first
                    while not sub.degraded_queue.empty():
                        alert = sub.degraded_queue.get_nowait()
                        yield f"event: observability_degraded\ndata: {json.dumps(alert)}\n\n".encode("utf-8")

                    try:
                        env = await asyncio.wait_for(sub.queue.get(), timeout=SSE_KEEPALIVE_SECONDS)
                    except asyncio.TimeoutError:
                        yield b": keepalive\n\n"
                        continue

                    if env is None:
                        break
                    c_num = env.exec_seq if effective_mode == "execution" else env.seq
                    if c_num <= last_sent:
                        continue
                    last_sent = c_num
                    sse_id = f"exec:{c_num}" if effective_mode == "execution" else f"global:{c_num}"
                    yield f"id: {sse_id}\nevent: ui_event\ndata: {json.dumps(env.to_dict())}\n\n".encode("utf-8")
            finally:
                broker.unregister(sub.sub_id)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/executions/{execution_id}/cancel")
    async def cancel_execution(execution_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            entry = svc.task_registry.get(execution_id) or svc.task_registry.get_by_project(execution_id)
            if entry is not None:
                _auth_project(caller, str(entry.project_uuid))
            body = await _read_json_optional(request)
            reason = str(body.get("reason") or "Cancelled by user")
            result = await svc.cancel_execution_async(execution_id, reason=reason)
            return JSONResponse(status_code=200, content=redact_secrets(result))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/executions/{execution_id}/pause")
    async def pause_execution(execution_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            entry = svc.task_registry.get(execution_id) or svc.task_registry.get_by_project(execution_id)
            if entry is not None:
                _auth_project(caller, str(entry.project_uuid))
            result = await svc.pause_execution_async(execution_id)
            return JSONResponse(status_code=200, content=redact_secrets(result))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/executions/{execution_id}/resume")
    async def resume_execution(execution_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            entry = svc.task_registry.get(execution_id) or svc.task_registry.get_by_project(execution_id)
            if entry is not None:
                _auth_project(caller, str(entry.project_uuid))
            result = await svc.resume_execution_async(execution_id)
            return JSONResponse(status_code=200, content=redact_secrets(result))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/artifacts/{project_id}/content")
    async def get_artifact_content(
        project_id: str,
        request: Request,
        path: str = Query(...),
    ) -> Response:
        """Safe path-confined artifact content delivery (text/plain) for sandboxed srcdoc."""
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            clean_pid = os.path.basename(project_id.strip())
            if not clean_pid or clean_pid != project_id or ".." in project_id:
                raise ValueError("Invalid project_id")
            base_dir = os.path.realpath(os.path.join(svc.builds_dir, clean_pid))
            target_path = os.path.realpath(os.path.join(base_dir, path.lstrip("/")))
            if not (target_path == base_dir or target_path.startswith(base_dir + os.sep)):
                return JSONResponse(status_code=403, content={"error": "Path traversal denied"})
            if not os.path.isfile(target_path):
                return JSONResponse(status_code=404, content={"error": "Artifact file not found"})
            content = Path(target_path).read_text(encoding="utf-8", errors="replace")
            return JSONResponse(
                status_code=200,
                content={"project_id": clean_pid, "path": path, "content": content},
            )
        except Exception as exc:
            return _error_response(exc)

    # ── Existing REST Endpoints (Preserved) ───────────────────────────────

    async def _read_json_optional(request: Request) -> Dict[str, Any]:
        raw = await request.body()
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON payload: {exc}") from exc

    @app.get("/api/system/status")
    async def get_system_status() -> Response:
        try:
            res = await _run_sync(svc.get_system_status)
            data = res.model_dump() if hasattr(res, "model_dump") else dict(res)
            data["journal_health"] = svc.event_store.get_health_status()
            return JSONResponse(status_code=200, content=redact_secrets(data))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects")
    async def list_projects(request: Request) -> Response:
        try:
            caller = _authenticate(request)
            projects = await _run_sync(svc.list_projects)
            allowed = caller.authorized_projects()
            if allowed is not None:
                projects = [p for p in projects if str(getattr(p, "project_id", "")) in allowed]
            return JSONResponse(
                status_code=200,
                content=redact_secrets([p.model_dump() for p in projects]),
            )
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects/{project_id}/output")
    async def get_project_output(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            res = await _run_sync(svc.get_project_output, project_id)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects/{project_id}/runtime")
    async def get_project_runtime(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            res = await _run_sync(svc.get_project_runtime_status, project_id)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects/{project_id}/export")
    async def export_project(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            res = await _run_sync(svc.export_project_deliverable, project_id)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects/{project_id}/download")
    async def download_project(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            pkg = await _run_sync(svc.get_deliverable_archive_path, project_id)
            return FileResponse(
                path=pkg["archive_path"],
                filename=pkg["filename"],
                media_type="application/gzip",
            )
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/projects/{project_id}/download-source")
    async def download_project_source(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            pkg = await _run_sync(svc.get_source_archive_path, project_id)
            return FileResponse(
                path=pkg["archive_path"],
                filename=pkg["filename"],
                media_type="application/gzip",
            )
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/workforce")
    async def get_workforce(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.list_workforce)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/workflows")
    async def get_workflows(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_workflows)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/executions")
    async def get_executions(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_executions)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/executions/drilldown")
    async def get_execution_drilldown_default(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_execution_drilldown, "latest")
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/executions/{execution_id}/drilldown")
    async def get_execution_drilldown(execution_id: str, request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_execution_drilldown, execution_id)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/reviews")
    async def get_reviews(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_reviews)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/artifacts")
    async def get_artifacts(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_artifacts)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/legacy")
    async def get_legacy(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_legacy_workspace)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/infrastructure")
    async def get_infrastructure(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_infrastructure)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/activity")
    async def get_activity(request: Request, limit: int = Query(default=50)) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_agent_activity, limit)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/models")
    async def get_models(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.list_models)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/nodes")
    async def get_nodes(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.list_nodes_detail)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/knowledge/pipeline")
    async def get_knowledge_pipeline(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_rag_pipeline)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/knowledge/documents")
    async def get_knowledge_documents(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_knowledge_documents)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/knowledge/chunks")
    async def get_knowledge_chunks(request: Request, doc_id: Optional[str] = Query(default=None)) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_knowledge_chunks, doc_id)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/knowledge/telemetry")
    async def get_knowledge_telemetry(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_knowledge_telemetry)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/knowledge/traces")
    async def get_knowledge_traces(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_knowledge_worker_traces)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/hitl/approvals")
    async def get_hitl_approvals(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_hitl_approvals)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/observability/dashboards")
    async def get_obs_dashboards(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_observability_dashboards)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/observability/current-node")
    async def get_obs_current_node(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_current_node_observability)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/observability/node")
    async def get_obs_node(request: Request, node_id: Optional[str] = Query(default=None)) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_node_observability, node_id)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/observability/fleet")
    async def get_obs_fleet(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_fleet_observability)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/experience")
    async def get_experience(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_experience)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/power-engines/deliveries")
    async def get_pe_deliveries(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_power_engine_deliveries)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/self-improvement")
    async def get_self_improvement(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_self_improvement_center)
            return JSONResponse(status_code=200, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/settings")
    async def get_settings(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_settings)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/toolchains")
    async def get_toolchains(request: Request) -> Response:
        try:
            _authenticate(request)
            res = await _run_sync(svc.get_toolchains)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.get("/api/auth/me")
    async def get_auth_me(request: Request) -> Response:
        try:
            caller = _authenticate(request)
            return JSONResponse(
                status_code=200,
                content={
                    "subject_id": caller.subject_id,
                    "method": caller.method,
                    "is_dev_bypass": caller.is_dev_bypass,
                    "allowed_projects": sorted(caller.authorized_projects()) if caller.authorized_projects() else None,
                },
            )
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/system/mode")
    async def set_system_mode(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            mode = WorkspaceMode(body.get("mode", "greenfield"))
            res = await _run_sync(svc.set_workspace_mode, mode)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/capabilities/execute")
    async def invoke_capability(request: Request) -> Response:
        try:
            caller = _authenticate(request)
            body = await _read_json_optional(request)
            if "project_id" in body:
                _auth_project(caller, str(body["project_id"]))
            req = CapabilityExecutionRequest(**body)
            res = await _run_sync(svc.execute_capability, req)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/intent/analyze")
    async def analyze_intent(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            req = IntentAnalysisRequest(**body)
            res = await _run_sync(svc.analyze_intent, req)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/intent/execute")
    async def execute_intent(request: Request, wait: bool = Query(default=False)) -> Response:
        try:
            caller = _authenticate(request)
            body = await _read_json_optional(request)
            ctx_proj = (body.get("context") or {}).get("project_id")
            if ctx_proj:
                _auth_project(caller, str(ctx_proj))
            req = IntentExecutionRequest(**body)
            if wait:
                res = await svc.execute_intent_pipeline_async(req)
                return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
            accepted = await svc.start_intent_execution_async(req)
            return JSONResponse(status_code=202, content=redact_secrets(accepted))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/intent/approve-stack")
    async def approve_stack(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            res = await _run_sync(svc.approve_tech_stack, body.get("approval_id", ""))
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/projects")
    async def create_project(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            req = ProjectCreateRequest(**body)
            res = await _run_sync(svc.create_project, req)
            return JSONResponse(status_code=201, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/projects/upload")
    async def upload_project(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            req = ProjectUploadRequest(**body)
            res = await _run_sync(svc.upload_project, req)
            return JSONResponse(status_code=201, content=redact_secrets(_serialize(res)))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/projects/{project_id}/run")
    @app.post("/api/projects/{project_id}/launch")
    async def launch_project(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            res = await _run_sync(svc.launch_project_runtime, project_id)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/projects/{project_id}/stop")
    async def stop_project(project_id: str, request: Request) -> Response:
        try:
            caller = _authenticate(request)
            _auth_project(caller, project_id)
            res = await _run_sync(svc.stop_project_runtime, project_id)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/knowledge/query")
    async def query_knowledge(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            res = await _run_sync(svc.query_knowledge, body.get("query", ""), body.get("top_k", 5))
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/power-engines/rag/execute")
    async def execute_rag(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            res = await _run_sync(svc.execute_rag_engine, body)
            return JSONResponse(status_code=200, content=redact_secrets(res))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/hitl/approvals")
    async def submit_hitl_approval(request: Request) -> Response:
        try:
            caller = _authenticate(request)
            body = await _read_json_optional(request)
            if "project_id" in body:
                _auth_project(caller, str(body["project_id"]))
            req = HITLDecisionRequest(**body)
            res = await _run_sync(svc.submit_hitl_decision, req)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/hitl/decision")
    async def submit_hitl_decision_alias(request: Request) -> Response:
        try:
            caller = _authenticate(request)
            body = await _read_json_optional(request)
            if "project_id" in body:
                _auth_project(caller, str(body["project_id"]))
            decision_raw = str(body.get("decision") or "").lower()
            approved = bool(body.get("approved")) if "approved" in body else (decision_raw == "approve")
            req = HITLDecisionRequest(
                approval_id=str(body.get("approval_id") or ""),
                approved=approved,
                reason=str(body.get("reason") or ""),
            )
            res = await _run_sync(svc.submit_hitl_decision, req)
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/models")
    async def register_model(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            req = ModelCreateOrUpdateRequest(**body)
            res = await _run_sync(svc.register_model, req)
            return JSONResponse(status_code=201, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/models/{model_id}/status")
    async def set_model_status(model_id: str, request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            res = await _run_sync(svc.toggle_model_status, model_id, body.get("status", "ONLINE"))
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/nodes")
    async def register_node(request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            req = NodeCreateOrUpdateRequest(**body)
            res = await _run_sync(svc.register_node, req)
            return JSONResponse(status_code=201, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.post("/api/nodes/{node_id}/status")
    async def set_node_status(node_id: str, request: Request) -> Response:
        try:
            _authenticate(request)
            body = await _read_json_optional(request)
            res = await _run_sync(svc.toggle_node_status, node_id, body.get("status", "ONLINE"))
            return JSONResponse(status_code=200, content=redact_secrets(res.model_dump()))
        except Exception as exc:
            return _error_response(exc)

    @app.delete("/api/models/{model_id}")
    async def delete_model(model_id: str, request: Request) -> Response:
        try:
            _authenticate(request)
            await _run_sync(svc.delete_model, model_id)
            return JSONResponse(status_code=200, content={"status": "deleted", "model_id": model_id})
        except Exception as exc:
            return _error_response(exc)

    @app.delete("/api/nodes/{node_id}")
    async def delete_node(node_id: str, request: Request) -> Response:
        try:
            _authenticate(request)
            await _run_sync(svc.delete_node, node_id)
            return JSONResponse(status_code=200, content={"status": "deleted", "node_id": node_id})
        except Exception as exc:
            return _error_response(exc)

    # ── Static Frontend Files ─────────────────────────────────────────────

    @app.get("/")
    async def serve_index() -> Response:
        index_path = resolved_web_dir / "index.html"
        if index_path.is_file():
            return FileResponse(str(index_path), media_type="text/html; charset=utf-8")
        return PlainTextResponse("AutoForge AI OS API", status_code=200)

    @app.get("/{file_path:path}")
    async def serve_static(file_path: str) -> Response:
        if file_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"error": f"API endpoint '/{file_path}' not found."})
        base = os.path.realpath(str(resolved_web_dir))
        candidate = os.path.realpath(os.path.join(base, file_path))
        if not (candidate == base or candidate.startswith(base + os.sep)):
            return JSONResponse(status_code=403, content={"error": "Forbidden"})
        if os.path.isfile(candidate):
            return FileResponse(candidate)
        return JSONResponse(status_code=404, content={"error": "Not found"})

    return app


class UvicornServerWrapper:
    """Backward-compatible wrapper around uvicorn.Server for existing test fixtures."""

    def __init__(self, app: FastAPI, host: str, port: int) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.listen(128)
        self.server_address: Tuple[str, int] = (self._sock.getsockname()[0], int(self._sock.getsockname()[1]))
        config = uvicorn.Config(app, host=self.server_address[0], port=self.server_address[1], log_level="warning")
        self._server = uvicorn.Server(config)

    def serve_forever(self) -> None:
        self._server.run(sockets=[self._sock])

    def shutdown(self) -> None:
        self._server.should_exit = True
        deadline = time.monotonic() + 3.0
        while getattr(self._server, "started", False) and not self._server.should_exit and time.monotonic() < deadline:
            time.sleep(0.02)

    def server_close(self) -> None:
        self._server.should_exit = True
        try:
            self._sock.close()
        except Exception:
            pass


AutoForgeRequestHandler = UvicornServerWrapper


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    service: Optional[AutoForgeApiService] = None,
    web_dir: Optional[str] = None,
    authenticator: Optional[ApiAuthenticator] = None,
) -> UvicornServerWrapper:
    """Factory creating a Uvicorn-backed server with HTTPServer-compatible lifecycle methods."""
    app = create_app(
        service=service,
        web_dir=web_dir,
        authenticator=authenticator,
        host=host,
        port=port,
    )
    return UvicornServerWrapper(app, host=host, port=port)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="AutoForge AI OS Product Experience Server")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface to bind")
    parser.add_argument("--port", type=int, default=8787, help="Port to bind")
    parser.add_argument("--web-dir", default=None, help="Directory containing web assets")
    parser.add_argument(
        "--allow-insecure-dev-auth",
        action="store_true",
        help="Explicitly disable API authentication (local development only).",
    )
    args = parser.parse_args()

    if args.allow_insecure_dev_auth:
        os.environ["AUTOFORGE_API_AUTH_DISABLED"] = "1"
        print("WARNING: API authentication DISABLED — local development only.")

    print(f"Starting AutoForge AI OS Product Experience on http://{args.host}:{args.port}")
    server = create_server(host=args.host, port=args.port, web_dir=args.web_dir)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping AutoForge server.")
        server.server_close()

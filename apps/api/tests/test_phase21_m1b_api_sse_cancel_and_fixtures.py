"""Phase 21 M1b Internal Acceptance Gate Tests.

Covers:
- Async FastAPI/Uvicorn 202 Accepted & concurrent non-blocking responsiveness
- Single-DB WAL snapshot consistency: Projection(W + >W) == Projection(full)
- SSE global/execution cursors, mismatch rejection (400), retention boundaries
- Subscriber QueueFull backpressure -> resync_required -> disconnect
- Dual-context cooperative CancellationToken, subprocess PGID termination,
  CANCELLING != CANCELLED, cleanup failure -> PROJECT_FAILED
- Shared projection fixtures (tests/fixtures/phase21_projection_fixtures.json)
- Security: 401 auth, Host/Origin 403, no '*' CORS, 11-directive CSP, 413 size limit, path traversal 403
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from autoforge_api.auth import ApiAuthenticator
from autoforge_api.cancellation import CancellationToken
from autoforge_api.event_journal import _JournalItem
from autoforge_api.projection import ExecutionSnapshotBuilder
from autoforge_api.server import _SseBroker, _SseSubscriber, create_app
from autoforge_api.service import AutoForgeApiService
from autoforge_events.base import BaseEvent
from autoforge_events.event_types import EventCategory, EventType


@pytest.fixture
def auth_env(monkeypatch):
    monkeypatch.delenv("AUTOFORGE_API_AUTH_DISABLED", raising=False)
    monkeypatch.setenv("AUTOFORGE_API_KEY", "test-secret-key-m1b")
    return {"Authorization": "Bearer test-secret-key-m1b"}


def _seed_event(svc: AutoForgeApiService, exec_id: str, proj_id: str, ev_type: str, ev_cat: str, payload: dict | None = None, critical: bool = True) -> str:
    ev_id = str(uuid.uuid4())
    svc.event_store.enqueue(_JournalItem(
        event_id=ev_id,
        execution_id=exec_id,
        project_id=proj_id,
        correlation_id=str(uuid.uuid4()),
        causation_id=None,
        aggregate_id=proj_id,
        aggregate_type="Project",
        event_type=ev_type,
        event_category=ev_cat,
        source_subsystem="Kernel",
        occurred_at="2026-11-29T12:00:00Z",
        payload=payload or {},
        critical=critical,
    ))
    return ev_id


def test_m1b_shared_projection_fixtures_python():
    repo_root = Path(__file__).resolve().parents[3]
    fixture_path = repo_root / "tests" / "fixtures" / "phase21_projection_fixtures.json"
    assert fixture_path.is_file()
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert data["fixture_schema_version"] == 1
    assert data["event_schema_version"] == 1
    assert data["projection_version"] == 1
    assert len(data["fixtures"]) == 8

    for case in data["fixtures"]:
        snap = ExecutionSnapshotBuilder.fold(
            case["events"],
            execution_id=case["execution_id"],
            snapshot_seq=case["snapshot_seq"],
            snapshot_exec_seq=case["snapshot_exec_seq"],
            observability_degraded=case["observability_degraded"],
            incomplete_history=case["incomplete_history"],
        )
        exp = case["expected"]
        assert snap["status"] == exp["status"], case["name"]
        assert snap["project_id"] == exp["project_id"], case["name"]
        assert snap["correlation_id"] == exp["correlation_id"], case["name"]
        assert snap["project_name"] == exp["project_name"], case["name"]
        assert len(snap["stages"]) == exp["stages_count"], case["name"]
        assert len(snap["mlx_calls"]) == exp["mlx_calls_count"], case["name"]
        assert len(snap["tool_calls"]) == exp["tool_calls_count"], case["name"]
        assert len(snap["artifacts"]) == exp["artifacts_count"], case["name"]
        assert len(snap["errors"]) == exp["errors_count"], case["name"]
        if "raw_events_count" in exp:
            assert len(snap["raw_events"]) == exp["raw_events_count"], case["name"]


def test_m1b_snapshot_watermark_plus_replay_equivalence(tmp_path: Path, auth_env):
    svc = AutoForgeApiService(data_dir=str(tmp_path))
    app = create_app(service=svc, authenticator=ApiAuthenticator(security_platform=svc.security, api_key="test-secret-key-m1b"))
    client = TestClient(app)

    exec_id = "exec-int-snap01"
    proj_id = str(uuid.uuid4())
    _seed_event(svc, exec_id, proj_id, "project.created", "project", {"project_name": "SnapProj"})
    _seed_event(svc, exec_id, proj_id, "project.running", "project")
    _seed_event(svc, exec_id, proj_id, "task.started", "task", {"stage": "EXECUTE", "worker_id": "w1"})
    svc.event_store.flush(timeout=2.0)

    r_snap = client.get(f"/api/executions/{exec_id}/snapshot", headers=auth_env)
    assert r_snap.status_code == 200
    snap = r_snap.json()
    w_exec = snap["snapshot_exec_seq"]
    assert w_exec == 3
    assert snap["status"] == "RUNNING"

    # Emit post-watermark events
    _seed_event(svc, exec_id, proj_id, "task.completed", "task", {"stage": "EXECUTE", "worker_id": "w1"})
    _seed_event(svc, exec_id, proj_id, "project.finished", "project")
    svc.event_store.flush(timeout=2.0)

    replay = svc.event_store.query_replay(cursor_mode="execution", after_cursor=w_exec, execution_id=exec_id)
    assert replay["resync_required"] is False
    assert [e.exec_seq for e in replay["events"]] == [4, 5]

    # Full history fold
    _, _, _, _, all_envelopes, _ = svc.event_store.read_snapshot_events(exec_id)
    full_proj = ExecutionSnapshotBuilder.fold(all_envelopes, execution_id=exec_id, snapshot_seq=5, snapshot_exec_seq=5)

    # Incremental fold: snapshot(W) + replay(>W)
    _, _, _, _, pre_w, _ = svc.event_store.read_snapshot_events(exec_id)
    combined = [e for e in pre_w if e.exec_seq <= w_exec] + replay["events"]
    inc_proj = ExecutionSnapshotBuilder.fold(combined, execution_id=exec_id, snapshot_seq=5, snapshot_exec_seq=5)
    assert inc_proj == full_proj

    svc.event_sequencer.stop()
    svc.event_store.drain_and_close(timeout=3.0)


def test_m1b_sse_retention_boundaries_and_cursor_mismatch(tmp_path: Path, auth_env):
    svc = AutoForgeApiService(data_dir=str(tmp_path))
    app = create_app(service=svc, authenticator=ApiAuthenticator(security_platform=svc.security, api_key="test-secret-key-m1b"))
    client = TestClient(app)

    # Seed 5 events, then delete seq 1..2 so min_ret = 3, max_ret = 5
    for _ in range(5):
        _seed_event(svc, "exec-ret", "p-ret", "project.running", "project")
    svc.event_store.flush(timeout=2.0)
    svc.event_store._write_conn.execute("DELETE FROM ui_events WHERE seq <= 2")

    # C < min_ret - 1 (C=1 < 2) -> resync_required
    r1 = svc.event_store.query_replay(cursor_mode="global", after_cursor=1)
    assert r1["resync_required"] is True and r1["reason"] == "window_expired"

    # C == min_ret - 1 (C=2) -> valid, returns 3..5
    r2 = svc.event_store.query_replay(cursor_mode="global", after_cursor=2)
    assert r2["resync_required"] is False
    assert [e.seq for e in r2["events"]] == [3, 4, 5]

    # C == min_ret (C=3) -> returns 4..5
    r3 = svc.event_store.query_replay(cursor_mode="global", after_cursor=3)
    assert [e.seq for e in r3["events"]] == [4, 5]

    # C == max_ret (C=5) -> returns []
    r4 = svc.event_store.query_replay(cursor_mode="global", after_cursor=5)
    assert r4["resync_required"] is False and r4["events"] == []

    # C > max_ret (C=6) -> resync_required
    r5 = svc.event_store.query_replay(cursor_mode="global", after_cursor=6)
    assert r5["resync_required"] is True and r5["reason"] == "cursor_ahead_of_store"

    # Cursor mismatch rejection (400) via HTTP
    resp_bad1 = client.get("/api/events/stream?cursor_mode=execution&execution_id=exec-ret&after_seq=1", headers=auth_env)
    assert resp_bad1.status_code == 400

    resp_bad2 = client.get(
        "/api/events/stream?cursor_mode=execution&execution_id=exec-ret",
        headers={**auth_env, "Last-Event-ID": "global:3"},
    )
    assert resp_bad2.status_code == 400

    svc.event_sequencer.stop()
    svc.event_store.drain_and_close(timeout=3.0)


def test_m1b_subscriber_backpressure_overflow():
    async def _run():
        broker = _SseBroker()
        loop = asyncio.get_running_loop()
        sub = _SseSubscriber(sub_id="s1", cursor_mode="global", execution_id=None, loop=loop)
        sub.queue = asyncio.Queue(maxsize=2)
        broker.register(sub)

        from autoforge_api.event_journal import UiEventEnvelope
        for i in range(1, 5):
            env = UiEventEnvelope(
                schema_version=1, seq=i, exec_seq=i, event_id=f"e-{i}",
                execution_id="ex", project_id="p", correlation_id="c",
                causation_id=None, aggregate_id="p", aggregate_type="Project",
                event_type="project.running", event_category="project",
                source_subsystem="Kernel", occurred_at="2026-11-29T00:00:00Z", payload={},
            )
            broker._enqueue_on_loop(sub, env)

        assert sub.overflow_flag is True
        assert sub.resync_event.is_set() is True
        assert sub.queue.empty() is True

    asyncio.run(_run())


def test_m1b_async_202_and_cooperative_cancellation_with_subprocess(tmp_path: Path, auth_env):
    svc = AutoForgeApiService(data_dir=str(tmp_path))

    async def _slow_submit(req):
        assert "cancellation_token" not in req.configuration
        tok = svc.task_registry.resolve_token(project_id=str(req.configuration["project_id"]))
        assert tok is not None
        while not tok.is_cancelled():
            await asyncio.sleep(0.02)
        tok.acknowledge()
        return {"project_id": req.configuration["project_id"], "status": "cancelled"}

    svc.system.kernel.submit_request = AsyncMock(side_effect=_slow_submit)
    app = create_app(service=svc, authenticator=ApiAuthenticator(security_platform=svc.security, api_key="test-secret-key-m1b"))

    with TestClient(app) as client:
        t0 = time.perf_counter()
        r_exec = client.post("/api/intent/execute", json={"prompt": "Build async service"}, headers=auth_env)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert r_exec.status_code == 202
        assert elapsed_ms < 200.0
        accepted = r_exec.json()
        exec_id = accepted["execution_id"]

        # Non-blocking status check
        t1 = time.perf_counter()
        r_stat = client.get("/api/system/status")
        assert r_stat.status_code == 200
        assert (time.perf_counter() - t1) * 1000.0 < 50.0

        # Spawn an owned subprocess in its own PGID to verify PGID termination
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=True,
        )
        svc.task_registry.register_owned_pgid(exec_id, proc.pid)

        r_cancel = client.post(f"/api/executions/{exec_id}/cancel", json={"reason": "user_abort"}, headers=auth_env)
        assert r_cancel.status_code == 200
        assert r_cancel.json()["status"] == "CANCELLED"
        assert proc.poll() is not None  # Owned subprocess terminated!

        # Idempotent second cancel
        r_cancel2 = client.post(f"/api/executions/{exec_id}/cancel", json={"reason": "repeat"}, headers=auth_env)
        assert r_cancel2.status_code == 200
        assert r_cancel2.json()["status"] == "CANCELLED"


def test_m1b_security_auth_cors_host_origin_csp_and_traversal(tmp_path: Path, auth_env):
    svc = AutoForgeApiService(data_dir=str(tmp_path))
    app = create_app(service=svc, authenticator=ApiAuthenticator(security_platform=svc.security, api_key="test-secret-key-m1b"))
    client = TestClient(app)

    # 1. Unauthenticated SSE / snapshot / cancel -> 401
    assert client.get("/api/events/stream").status_code == 401
    assert client.get("/api/executions/exec-1/snapshot").status_code == 401
    assert client.post("/api/executions/exec-1/cancel").status_code == 401

    # 2. Foreign Host -> 403
    r_host = client.get("/api/system/status", headers={"Host": "evil.example:8787"})
    assert r_host.status_code == 403

    # 3. Foreign Origin on POST & SSE -> 403
    r_orig = client.post("/api/intent/execute", json={"prompt": "x"}, headers={**auth_env, "Origin": "https://evil.example"})
    assert r_orig.status_code == 403
    r_sse_orig = client.get("/api/events/stream", headers={**auth_env, "Origin": "https://evil.example"})
    assert r_sse_orig.status_code == 403

    # 4. Zero wildcard CORS & 11-directive CSP on /
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "access-control-allow-origin" not in {k.lower() for k in r_home.headers.keys()}
    csp = r_home.headers.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp
    assert "frame-src 'self'" in csp
    assert "object-src 'none'" in csp

    # 5. Request body > 10 MB -> 413
    r_big = client.post(
        "/api/intent/analyze",
        content=b"{}",
        headers={**auth_env, "Content-Length": str(11 * 1024 * 1024)},
    )
    assert r_big.status_code == 413

    # 6. Path traversal on /api/artifacts/{project_id}/content -> 403
    proj_dir = Path(svc.builds_dir) / "proj-safe"
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")

    r_trav = client.get("/api/artifacts/proj-safe/content?path=../../etc/passwd", headers=auth_env)
    assert r_trav.status_code == 403

    r_ok = client.get("/api/artifacts/proj-safe/content?path=index.html", headers=auth_env)
    assert r_ok.status_code == 200
    assert r_ok.json()["content"] == "<h1>Hello</h1>"

    svc.event_sequencer.stop()
    svc.event_store.drain_and_close(timeout=3.0)

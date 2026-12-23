#!/usr/bin/env python3
"""Lifecycle manager for AutoForge's local MLX Authority OpenAI-compatible server."""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
PID_FILE = REPO_ROOT / ".autoforge" / "mlx_authority_server.pid"
LOG_FILE = REPO_ROOT / ".autoforge" / "mlx_authority_server.log"

DEFAULT_AUTHORITY_MODEL = "mlx-community/KAT-Coder-V2.5-Dev-OptiQ-4bit-REAP-18B"
DEFAULT_RUNTIME_URL = "http://127.0.0.1:19801/v1"


def resolve_config() -> tuple[str, str, str, int]:
    """Resolve model, base_url, host, and port from environment with canonical defaults."""
    model = (os.environ.get("AUTOFORGE_AUTHORITY_MODEL") or "").strip() or DEFAULT_AUTHORITY_MODEL
    base_url = (os.environ.get("AUTOFORGE_LOCAL_RUNTIME_URL") or "").strip() or DEFAULT_RUNTIME_URL
    base_url = base_url.rstrip("/")
    parsed = urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 19801
    return model, base_url, host, port


def probe_models_endpoint(base_url: str, timeout: float = 2.0) -> list[str] | None:
    """Return installed model IDs from /models if server is healthy, else None."""
    try:
        req = urllib.request.Request(f"{base_url}/models", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
        data = payload.get("data") or []
        return [str(item.get("id")) for item in data if isinstance(item, dict) and item.get("id")]
    except Exception:
        return None


def _read_pid() -> int | None:
    if not PID_FILE.exists():
        return None
    try:
        pid = int(PID_FILE.read_text().strip())
        os.kill(pid, 0)
        return pid
    except Exception:
        PID_FILE.unlink(missing_ok=True)
        return None


def start_server(
    *,
    timeout_s: float = 90.0,
    max_tokens: int = 4096,
    decode_concurrency: int = 2,
    prompt_concurrency: int = 1,
    prompt_cache_bytes: int = 2_147_483_648,
) -> dict:
    """Start the MLX Authority server if not already running; wait for readiness."""
    model, base_url, host, port = resolve_config()

    existing_models = probe_models_endpoint(base_url)
    if existing_models is not None:
        return {
            "status": "already_running",
            "model": model,
            "base_url": base_url,
            "pid": _read_pid(),
            "models_count": len(existing_models),
        }

    existing_pid = _read_pid()
    if existing_pid is not None:
        raise RuntimeError(
            f"Tracked MLX server process pid={existing_pid} exists but {base_url}/models is not healthy"
        )

    py_bin = str(VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable))
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        py_bin,
        "-m",
        "mlx_lm",
        "server",
        "--model",
        model,
        "--host",
        host,
        "--port",
        str(port),
        "--max-tokens",
        str(max_tokens),
        "--temp",
        "0.0",
        "--decode-concurrency",
        str(decode_concurrency),
        "--prompt-concurrency",
        str(prompt_concurrency),
        "--prompt-cache-bytes",
        str(prompt_cache_bytes),
    ]

    log_fh = open(LOG_FILE, "a")
    proc = subprocess.Popen(
        cmd,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    PID_FILE.write_text(str(proc.pid))

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rc = proc.poll()
        if rc is not None:
            PID_FILE.unlink(missing_ok=True)
            raise RuntimeError(f"MLX Authority server exited prematurely with code {rc}; see {LOG_FILE}")
        models = probe_models_endpoint(base_url, timeout=2.0)
        if models is not None:
            return {
                "status": "started",
                "model": model,
                "base_url": base_url,
                "pid": proc.pid,
                "models_count": len(models),
            }
        time.sleep(0.5)

    stop_server()
    raise TimeoutError(f"MLX Authority server did not become ready at {base_url} within {timeout_s}s")


def stop_server(timeout_s: float = 10.0) -> dict:
    """Cleanly stop the tracked MLX Authority server process."""
    pid = _read_pid()
    if pid is None:
        return {"status": "not_running", "pid": None}

    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
            time.sleep(0.25)
        except OSError:
            PID_FILE.unlink(missing_ok=True)
            return {"status": "stopped", "pid": pid}

    os.kill(pid, signal.SIGKILL)
    PID_FILE.unlink(missing_ok=True)
    return {"status": "killed", "pid": pid}


def status_server() -> dict:
    """Return current server PID and endpoint health status."""
    model, base_url, _, _ = resolve_config()
    pid = _read_pid()
    models = probe_models_endpoint(base_url)
    return {
        "model": model,
        "base_url": base_url,
        "pid": pid,
        "healthy": models is not None,
        "models_count": len(models) if models is not None else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AutoForge MLX Authority Server Lifecycle")
    parser.add_argument("action", choices=["start", "stop", "restart", "status"])
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args()

    if args.action == "start":
        res = start_server(timeout_s=args.timeout)
    elif args.action == "stop":
        res = stop_server()
    elif args.action == "restart":
        stop_server()
        res = start_server(timeout_s=args.timeout)
    else:
        res = status_server()

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

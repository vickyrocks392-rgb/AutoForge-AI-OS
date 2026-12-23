"""Thread-safe + Async Dual-Context Cooperative Cancellation & Task Registry.

Implements Gate 0.1 Freeze Section 9:
- Synchronizes threading.Event (worker threads) and asyncio.Event (Uvicorn loop)
  under a single threading.Lock.
- Enforces CANCELLING != CANCELLED: terminal PROJECT_CANCELLED is emitted only
  after execution stops and owned subprocess/staging cleanup completes.
- Never terminates the external MLX server.
"""

from __future__ import annotations

import asyncio
import contextvars
import os
import signal
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Literal, Optional, Set


class ExecutionCancelledError(Exception):
    """Raised at safe cooperative boundaries when an execution is cancelled."""

    def __init__(self, reason: str = "Cancelled by user") -> None:
        super().__init__(reason)
        self.reason = reason


_ACTIVE_CANCELLATION_TOKEN: contextvars.ContextVar[Optional["CancellationToken"]] = contextvars.ContextVar(
    "_ACTIVE_CANCELLATION_TOKEN", default=None
)


def get_active_cancellation_token() -> Optional["CancellationToken"]:
    """Return the active CancellationToken for the current async task or thread."""
    return _ACTIVE_CANCELLATION_TOKEN.get()


def set_active_cancellation_token(token: Optional["CancellationToken"]) -> contextvars.Token:
    """Bind a CancellationToken to the current context."""
    return _ACTIVE_CANCELLATION_TOKEN.set(token)


def reset_active_cancellation_token(ctx_token: contextvars.Token) -> None:
    """Restore previous CancellationToken binding."""
    _ACTIVE_CANCELLATION_TOKEN.reset(ctx_token)


class CancellationToken:
    """Dual-context cancellation primitive bridging asyncio and worker threads."""

    def __init__(
        self,
        execution_id: str,
        project_id: Optional[str] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ) -> None:
        self.execution_id = execution_id
        self.project_id = project_id
        self._loop = loop
        self._lock = threading.Lock()
        self._state: Literal["ACTIVE", "CANCELLING", "CANCELLED", "FAILED"] = "ACTIVE"
        self._reason: Optional[str] = None
        self._requested_at: Optional[datetime] = None
        self._cleanup_error: Optional[str] = None
        self._thread_flag = threading.Event()
        self._async_flag = asyncio.Event() if loop is not None else None
        self.ack_event = threading.Event()
        self.cleanup_complete = threading.Event()

    @property
    def state(self) -> Literal["ACTIVE", "CANCELLING", "CANCELLED", "FAILED"]:
        with self._lock:
            return self._state

    @property
    def reason(self) -> Optional[str]:
        with self._lock:
            return self._reason

    @property
    def requested_at(self) -> Optional[datetime]:
        with self._lock:
            return self._requested_at

    @property
    def cleanup_error(self) -> Optional[str]:
        with self._lock:
            return self._cleanup_error

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop
            if self._async_flag is None:
                self._async_flag = asyncio.Event()
            if self._thread_flag.is_set():
                loop.call_soon_threadsafe(self._async_flag.set)

    def cancel(self, reason: str = "Cancelled by user") -> bool:
        """Request cooperative cancellation. Returns True if transitioned from ACTIVE."""
        with self._lock:
            if self._state != "ACTIVE":
                return False
            self._state = "CANCELLING"
            self._reason = reason
            self._requested_at = datetime.now(timezone.utc)
            self._thread_flag.set()
            if self._loop is not None and self._async_flag is not None and not self._loop.is_closed():
                try:
                    self._loop.call_soon_threadsafe(self._async_flag.set)
                except RuntimeError:
                    pass
            return True

    def is_cancelled(self) -> bool:
        """Thread-safe, lock-free check for cooperative cancellation."""
        return self._thread_flag.is_set()

    def check_cancelled(self) -> None:
        """Raise ExecutionCancelledError if cancellation has been requested."""
        if self._thread_flag.is_set():
            raise ExecutionCancelledError(self._reason or "Cancelled by user")

    def acknowledge(self) -> None:
        """Signal that execution has observed cancellation and stopped scheduling new work."""
        self.ack_event.set()

    def mark_cancelled(self) -> None:
        with self._lock:
            self._state = "CANCELLED"
            self.cleanup_complete.set()

    def mark_cleanup_failed(self, error: str) -> None:
        with self._lock:
            self._state = "FAILED"
            self._cleanup_error = error
            self.cleanup_complete.set()

    async def wait_cancelled(self) -> None:
        if self._async_flag is not None:
            await self._async_flag.wait()
        else:
            while not self._thread_flag.is_set():
                await asyncio.sleep(0.05)


@dataclass
class ExecutionEntry:
    execution_id: str
    project_uuid: uuid.UUID
    correlation_uuid: uuid.UUID
    token: CancellationToken
    task: Optional[asyncio.Task[Any]] = None
    owned_pgids: Set[int] = field(default_factory=set)
    cancel_in_progress: bool = False
    cancel_future: Optional[asyncio.Future[Any]] = None
    terminal_status: Optional[str] = None


class ExecutionTaskRegistry:
    """Tracks active async executions, CancellationTokens, and owned subprocess process groups."""

    def __init__(self, max_terminal_entries: int = 500) -> None:
        self._lock = threading.Lock()
        self._entries: Dict[str, ExecutionEntry] = {}
        self._by_project: Dict[str, str] = {}
        self._max_terminal_entries = max(1, int(max_terminal_entries))
        self._terminal_history: OrderedDict[str, str] = OrderedDict()
        self._terminal_by_project: OrderedDict[str, str] = OrderedDict()
        self._pending_pgid_cleanup: Dict[str, list[int]] = {}

    def register(
        self,
        execution_id: str,
        project_uuid: uuid.UUID,
        correlation_uuid: uuid.UUID,
        token: CancellationToken,
        task: Optional[asyncio.Task[Any]] = None,
    ) -> ExecutionEntry:
        entry = ExecutionEntry(
            execution_id=execution_id,
            project_uuid=project_uuid,
            correlation_uuid=correlation_uuid,
            token=token,
            task=task,
        )
        with self._lock:
            self._entries[execution_id] = entry
            self._by_project[str(project_uuid)] = execution_id
        return entry

    def set_task(self, execution_id: str, task: asyncio.Task[Any]) -> None:
        with self._lock:
            if execution_id in self._entries:
                self._entries[execution_id].task = task

    def get(self, execution_id: str) -> Optional[ExecutionEntry]:
        with self._lock:
            return self._entries.get(execution_id)

    def get_by_project(self, project_id: str) -> Optional[ExecutionEntry]:
        with self._lock:
            exec_id = self._by_project.get(str(project_id))
            return self._entries.get(exec_id) if exec_id else None

    def resolve_token(
        self,
        execution_id: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> Optional[CancellationToken]:
        """Thread-safe lookup of active CancellationToken by execution_id or project_id."""
        with self._lock:
            entry: Optional[ExecutionEntry] = None
            if execution_id:
                entry = self._entries.get(str(execution_id))
            if entry is None and project_id:
                mapped = self._by_project.get(str(project_id))
                if mapped:
                    entry = self._entries.get(mapped)
            if entry is None or entry.terminal_status is not None:
                return None
            return entry.token

    def mark_terminal(self, execution_id: str, status: str) -> None:
        """Record terminal status, release heavy task/PGID references, and evict bounded history."""
        with self._lock:
            entry = self._entries.pop(str(execution_id), None)
            proj_key: Optional[str] = None
            if entry is not None:
                entry.terminal_status = status
                entry.task = None
                if entry.owned_pgids:
                    self._pending_pgid_cleanup[str(execution_id)] = list(entry.owned_pgids)
                    entry.owned_pgids.clear()
                proj_key = str(entry.project_uuid)
                self._by_project.pop(proj_key, None)

            self._terminal_history[str(execution_id)] = status
            self._terminal_history.move_to_end(str(execution_id))
            while len(self._terminal_history) > self._max_terminal_entries:
                self._terminal_history.popitem(last=False)

            if proj_key:
                self._terminal_by_project[proj_key] = status
                self._terminal_by_project.move_to_end(proj_key)
                while len(self._terminal_by_project) > self._max_terminal_entries:
                    self._terminal_by_project.popitem(last=False)

    def get_terminal_status(self, execution_id_or_project_id: str) -> Optional[str]:
        """Return recorded terminal status for an already-completed/cancelled execution."""
        key = str(execution_id_or_project_id)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and entry.terminal_status is not None:
                return entry.terminal_status
            if key in self._terminal_history:
                return self._terminal_history[key]
            return self._terminal_by_project.get(key)

    def register_owned_pgid(self, execution_id: str, pgid: int) -> None:
        with self._lock:
            if execution_id in self._entries:
                self._entries[execution_id].owned_pgids.add(pgid)

    def terminate_owned_subprocesses(self, execution_id: str, sigterm_wait: float = 3.0) -> Optional[str]:
        """Terminate owned process groups (SIGTERM -> 3s -> SIGKILL). Never touches MLX."""
        with self._lock:
            entry = self._entries.get(str(execution_id))
            pgids = list(entry.owned_pgids) if entry and entry.owned_pgids else []
            pending = self._pending_pgid_cleanup.pop(str(execution_id), [])
            for p in pending:
                if p not in pgids:
                    pgids.append(p)
        if not pgids:
            return None
        errors: list[str] = []
        for pgid in pgids:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except ProcessLookupError:
                continue
            except Exception as exc:
                errors.append(f"SIGTERM pgid={pgid}: {exc}")

        deadline = time.monotonic() + sigterm_wait
        remaining = list(pgids)
        while remaining and time.monotonic() < deadline:
            still_alive = []
            for pgid in remaining:
                try:
                    os.killpg(pgid, 0)
                    still_alive.append(pgid)
                except ProcessLookupError:
                    pass
                except Exception:
                    pass
            remaining = still_alive
            if remaining:
                time.sleep(0.1)

        for pgid in remaining:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except Exception as exc:
                errors.append(f"SIGKILL pgid={pgid}: {exc}")

        return "; ".join(errors) if errors else None

    def active_execution_ids(self) -> list[str]:
        with self._lock:
            return [
                eid
                for eid, entry in self._entries.items()
                if entry.terminal_status is None and entry.task is not None and not entry.task.done()
            ]

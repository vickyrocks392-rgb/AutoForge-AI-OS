"""Durable SQLite WAL UI Event Journal, Sequencer, and First-Failure Safety.

Implements Gate 0.1 Freeze Sections 5, 6, and 7:
- ``CanonicalEventBus`` remains the sole internal domain-event authority.
- ``UiEventStore`` is a downstream durable journal and replay source only.
- ``JournalWriterThread`` drains a bounded queue (maxsize=4096, 10% reserved
  for critical events) and commits to SQLite WAL *before* SSE fan-out.
- First critical persistence failure writes an atomic emergency sidecar
  (temp -> fsync -> os.replace -> dir fsync), marks observability degraded,
  and invokes the safe-checkpoint halt callback.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import sqlite3
import threading
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from autoforge_events.base import BaseEvent as DomainBaseEvent
from autoforge_api.redaction import redact_secrets

logger = logging.getLogger("autoforge.api.event_journal")

QUEUE_MAXSIZE = 4096
CRITICAL_RESERVED_SLOTS = 410
HIGH_WATER_THRESHOLD = QUEUE_MAXSIZE - CRITICAL_RESERVED_SLOTS  # 3686 (90%)
DEFAULT_RETENTION_MAX_EVENTS = 100_000
DEFAULT_RETENTION_DAYS = 7

_CRITICAL_EVENT_PREFIXES = ("project.", "approval.", "recovery.")
_CRITICAL_EXACT_TYPES = {
    "failure.detected",
    "artifact.created",
    "execution.started",
    "execution.completed",
    "execution.failed",
    "execution.paused",
    "execution.resumed",
    "execution.cancelled",
    "execution.timed_out",
}


def is_critical_event(event_type: str, metadata: Dict[str, Any] | None = None) -> bool:
    """Return True if an event is critical for auditability, cancellation, or recovery."""
    meta = metadata or {}
    t_kind = meta.get("telemetry_kind")
    if t_kind in {"mlx_inference", "tool_call"}:
        return False
    orig_type = str(meta.get("original_event_type") or "")
    if orig_type.startswith("STAGE_"):
        return False
    et = event_type.lower()
    if et.startswith(_CRITICAL_EVENT_PREFIXES) or et in _CRITICAL_EXACT_TYPES:
        return True
    return False


def _atomic_write_json_with_dir_fsync(path: Path, payload: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Atomically write JSON: temp file -> fsync(file) -> os.replace -> fsync(dir_fd)."""
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(str(tmp_path), str(path))
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        return True, None
    except Exception as exc:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        return False, str(exc)


def _fsync_dir(directory: Path) -> None:
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        pass


@dataclass(frozen=True)
class UiEventEnvelope:
    """Canonical serialized envelope delivered to SSE and snapshot projections."""

    schema_version: int
    seq: int
    exec_seq: int
    event_id: str
    execution_id: Optional[str]
    project_id: Optional[str]
    correlation_id: Optional[str]
    causation_id: Optional[str]
    aggregate_id: Optional[str]
    aggregate_type: Optional[str]
    event_type: str
    event_category: str
    source_subsystem: str
    occurred_at: str
    payload: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "seq": self.seq,
            "exec_seq": self.exec_seq,
            "event_id": self.event_id,
            "execution_id": self.execution_id,
            "project_id": self.project_id,
            "correlation_id": self.correlation_id,
            "causation_id": self.causation_id,
            "aggregate_id": self.aggregate_id,
            "aggregate_type": self.aggregate_type,
            "event_type": self.event_type,
            "event_category": self.event_category,
            "source_subsystem": self.source_subsystem,
            "occurred_at": self.occurred_at,
            "payload": self.payload,
        }


@dataclass
class _JournalItem:
    event_id: str
    execution_id: Optional[str]
    project_id: Optional[str]
    correlation_id: Optional[str]
    causation_id: Optional[str]
    aggregate_id: Optional[str]
    aggregate_type: Optional[str]
    event_type: str
    event_category: str
    source_subsystem: str
    occurred_at: str
    payload: Dict[str, Any]
    critical: bool


class UiEventStore:
    """Durable SQLite WAL UI event journal with dedicated writer thread and first-failure safety."""

    def __init__(
        self,
        data_dir: Path | str,
        *,
        on_commit: Optional[Callable[[UiEventEnvelope], None]] = None,
        on_degraded: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_critical_failure: Optional[Callable[[Optional[str], str], None]] = None,
        retention_max_events: int = DEFAULT_RETENTION_MAX_EVENTS,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        queue_maxsize: int = QUEUE_MAXSIZE,
        high_water_threshold: int = HIGH_WATER_THRESHOLD,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._state_dir = self._data_dir / ".autoforge"
        self._state_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._state_dir / "ui_events.db"
        self._sidecar_path = self._state_dir / "journal_degraded.json"
        self._session_marker_path = self._state_dir / "active_journal_session"

        self._on_commit = on_commit
        self._on_degraded = on_degraded
        self._on_critical_failure = on_critical_failure
        self._retention_max_events = retention_max_events
        self._retention_days = retention_days
        self._queue_maxsize = queue_maxsize
        self._high_water_threshold = high_water_threshold

        self._lock = threading.RLock()
        self._observability_degraded = False
        self._degraded_since: Optional[str] = None
        self._last_persistence_error: Optional[str] = None
        self._shed_event_count = 0
        self._missing_event_count = 0
        self._persistence_failure_count = 0
        self._last_confirmed_seq = 0
        self._last_confirmed_exec_seq: Dict[str, int] = {}
        self._project_to_execution: Dict[str, str] = {}
        self._project_to_correlation: Dict[str, str] = {}
        self._affected_executions: set[str] = set()
        self._failed_alerts: deque[Dict[str, Any]] = deque(maxlen=200)
        self._startup_reconciliation_notes: List[str] = []

        self._queue: queue.Queue[Optional[_JournalItem]] = queue.Queue(maxsize=self._queue_maxsize)
        self._closed = False
        self._drain_complete = False

        self._write_conn: Optional[sqlite3.Connection] = None
        self._init_db_and_reconcile()

        # Write active session marker (fsync file + dir)
        session_payload = {
            "pid": os.getpid(),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "db_path": str(self._db_path),
        }
        ok, err = _atomic_write_json_with_dir_fsync(self._session_marker_path, session_payload)
        if not ok:
            self._startup_reconciliation_notes.append(f"Could not write active_journal_session: {err}")

        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            name="UiEventJournalWriter",
            daemon=True,
        )
        self._writer_thread.start()

    def _open_connection(self, readonly: bool = False) -> sqlite3.Connection:
        if readonly:
            uri = f"file:{self._db_path}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False, isolation_level=None)
        else:
            conn = sqlite3.connect(str(self._db_path), check_same_thread=False, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        if not readonly:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA wal_autocheckpoint=1000")
        return conn

    def _init_db_and_reconcile(self) -> None:
        prior_sidecar: Optional[Dict[str, Any]] = None
        if self._sidecar_path.exists():
            try:
                prior_sidecar = json.loads(self._sidecar_path.read_text(encoding="utf-8"))
            except Exception as exc:
                prior_sidecar = {"parse_error": str(exc)}

        prior_session_leftover = self._session_marker_path.exists()

        try:
            self._write_conn = self._open_connection(readonly=False)
            self._write_conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ui_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    exec_seq INTEGER NOT NULL,
                    event_id TEXT UNIQUE NOT NULL,
                    execution_id TEXT,
                    project_id TEXT,
                    correlation_id TEXT,
                    causation_id TEXT,
                    aggregate_id TEXT,
                    aggregate_type TEXT,
                    event_type TEXT NOT NULL,
                    event_category TEXT NOT NULL,
                    source_subsystem TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    schema_version INTEGER NOT NULL DEFAULT 1,
                    payload_json TEXT NOT NULL
                )
                """
            )
            self._write_conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ui_events_exec_seq ON ui_events(execution_id, exec_seq)"
            )
            self._write_conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ui_events_project ON ui_events(project_id, seq)"
            )
            self._write_conn.execute(
                """
                CREATE TABLE IF NOT EXISTS journal_health (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    execution_id TEXT,
                    incomplete_history INTEGER NOT NULL DEFAULT 1,
                    reason TEXT NOT NULL,
                    first_failed_event_id TEXT,
                    last_confirmed_seq INTEGER,
                    recorded_at TEXT NOT NULL
                )
                """
            )
            row = self._write_conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM ui_events").fetchone()
            self._last_confirmed_seq = int(row["m"]) if row else 0

            # Startup reconciliation for prior crashes, incomplete drains, or sidecars
            now_iso = datetime.now(timezone.utc).isoformat()
            if prior_sidecar is not None:
                self._observability_degraded = True
                self._degraded_since = prior_sidecar.get("occurred_at") or now_iso
                self._last_persistence_error = prior_sidecar.get("failure_reason") or "prior_journal_degraded_sidecar"
                affected = prior_sidecar.get("affected_executions") or ["__global__"]
                for eid in affected:
                    self._affected_executions.add(str(eid))
                    self._write_conn.execute(
                        """
                        INSERT INTO journal_health (execution_id, incomplete_history, reason, first_failed_event_id, last_confirmed_seq, recorded_at)
                        VALUES (?, 1, ?, ?, ?, ?)
                        """,
                        (
                            str(eid),
                            str(self._last_persistence_error),
                            prior_sidecar.get("first_failed_event_id"),
                            prior_sidecar.get("last_confirmed_seq", self._last_confirmed_seq),
                            now_iso,
                        ),
                    )
                self._startup_reconciliation_notes.append(f"Reconciled prior journal_degraded.json for {affected}")

            if prior_session_leftover:
                self._observability_degraded = True
                self._degraded_since = self._degraded_since or now_iso
                self._last_persistence_error = self._last_persistence_error or "unclean_shutdown_or_crash"
                # Mark any executions without a terminal event as incomplete
                non_terminal_rows = self._write_conn.execute(
                    """
                    SELECT DISTINCT execution_id FROM ui_events
                    WHERE execution_id IS NOT NULL
                      AND execution_id NOT IN (
                          SELECT DISTINCT execution_id FROM ui_events
                          WHERE execution_id IS NOT NULL
                            AND event_type IN ('project.finished', 'project.failed', 'project.cancelled')
                      )
                    """
                ).fetchall()
                targets = [str(r["execution_id"]) for r in non_terminal_rows] or ["__global__"]
                for eid in targets:
                    self._affected_executions.add(eid)
                    self._write_conn.execute(
                        """
                        INSERT INTO journal_health (execution_id, incomplete_history, reason, first_failed_event_id, last_confirmed_seq, recorded_at)
                        VALUES (?, 1, 'unclean_shutdown_or_crash', NULL, ?, ?)
                        """,
                        (eid, self._last_confirmed_seq, now_iso),
                    )
                self._startup_reconciliation_notes.append(f"Reconciled leftover active_journal_session for {targets}")

        except Exception as exc:
            self._observability_degraded = True
            self._degraded_since = datetime.now(timezone.utc).isoformat()
            self._last_persistence_error = f"startup_sqlite_init_failed: {exc}"
            self._write_conn = None
            logger.error("Failed to initialize ui_events.db: %s", exc)

    def register_execution(
        self,
        execution_id: str,
        project_id: str,
        correlation_id: Optional[str] = None,
    ) -> None:
        """Associate a project_id with its canonical execution_id and correlation_id."""
        with self._lock:
            self._project_to_execution[str(project_id)] = str(execution_id)
            if correlation_id:
                self._project_to_correlation[str(project_id)] = str(correlation_id)

    def resolve_execution_id(self, project_id: Optional[str]) -> Optional[str]:
        if not project_id:
            return None
        with self._lock:
            return self._project_to_execution.get(str(project_id))

    def resolve_correlation_id(self, project_id: Optional[str]) -> Optional[str]:
        if not project_id:
            return None
        with self._lock:
            return self._project_to_correlation.get(str(project_id))

    def set_callbacks(
        self,
        *,
        on_commit: Optional[Callable[[UiEventEnvelope], None]] = None,
        on_degraded: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_critical_failure: Optional[Callable[[Optional[str], str], None]] = None,
    ) -> None:
        if on_commit is not None:
            self._on_commit = on_commit
        if on_degraded is not None:
            self._on_degraded = on_degraded
        if on_critical_failure is not None:
            self._on_critical_failure = on_critical_failure

    def enqueue(self, item: _JournalItem) -> bool:
        """Enqueue a redacted event for durable persistence. Returns True if accepted."""
        if self._closed:
            return False
        if not self._writer_thread.is_alive():
            self._handle_persistence_failure(item, "journal_writer_thread_dead")
            return False

        q_len = self._queue.qsize()
        if not item.critical and q_len >= self._high_water_threshold:
            self._handle_informational_shed(item, f"high_water_shed (qsize={q_len}>={self._high_water_threshold})")
            return False

        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            self._handle_persistence_failure(item, f"journal_queue_full (maxsize={self._queue_maxsize})")
            return False

    def _handle_informational_shed(self, item: _JournalItem, reason: str) -> None:
        alert: Dict[str, Any]
        with self._lock:
            self._observability_degraded = True
            now_iso = datetime.now(timezone.utc).isoformat()
            self._degraded_since = self._degraded_since or now_iso
            self._last_persistence_error = reason
            self._shed_event_count += 1
            self._missing_event_count += 1
            if item.execution_id:
                self._affected_executions.add(item.execution_id)
            alert = {
                "event_id": item.event_id,
                "execution_id": item.execution_id,
                "event_type": item.event_type,
                "event_category": item.event_category,
                "occurred_at": item.occurred_at,
                "failure_reason": reason,
                "critical": False,
                "last_confirmed_seq": self._last_confirmed_seq,
            }
            self._failed_alerts.append(alert)
            self._write_degraded_sidecar_locked(alert)
        self._notify_degraded(alert)

    def _handle_persistence_failure(self, item: _JournalItem, reason: str) -> None:
        alert: Dict[str, Any]
        with self._lock:
            self._observability_degraded = True
            now_iso = datetime.now(timezone.utc).isoformat()
            self._degraded_since = self._degraded_since or now_iso
            self._last_persistence_error = reason
            self._persistence_failure_count += 1
            self._missing_event_count += 1
            if item.execution_id:
                self._affected_executions.add(item.execution_id)
            alert = {
                "event_id": item.event_id,
                "execution_id": item.execution_id,
                "event_type": item.event_type,
                "event_category": item.event_category,
                "occurred_at": item.occurred_at,
                "failure_reason": reason,
                "critical": item.critical,
                "last_confirmed_seq": self._last_confirmed_seq,
            }
            self._failed_alerts.append(alert)
            self._write_degraded_sidecar_locked(alert)

        self._notify_degraded(alert)
        if item.critical and self._on_critical_failure is not None:
            try:
                self._on_critical_failure(item.execution_id, reason)
            except Exception as exc:
                logger.error("on_critical_failure callback raised: %s", exc)

    def _write_degraded_sidecar_locked(self, alert: Dict[str, Any]) -> None:
        sidecar_payload = {
            "degraded": True,
            "affected_executions": sorted(self._affected_executions) or ["__global__"],
            "first_failed_event_id": alert.get("event_id"),
            "event_type": alert.get("event_type"),
            "event_category": alert.get("event_category"),
            "last_confirmed_seq": self._last_confirmed_seq,
            "failure_reason": alert.get("failure_reason"),
            "occurred_at": self._degraded_since or alert.get("occurred_at"),
            "missing_event_count": self._missing_event_count,
            "shed_event_count": self._shed_event_count,
        }
        ok, err = _atomic_write_json_with_dir_fsync(self._sidecar_path, sidecar_payload)
        if not ok:
            # Honest fallback when filesystem itself is unavailable (e.g., ENOSPC / read-only)
            logger.error(
                "CRITICAL: Unable to persist journal_degraded.json (%s); relying on in-memory degraded state + safe-checkpoint halt.",
                err,
            )

    def _notify_degraded(self, alert: Dict[str, Any]) -> None:
        if self._on_degraded is not None:
            try:
                self._on_degraded({
                    "observability_degraded": True,
                    "missing_event_count": self._missing_event_count,
                    "shed_event_count": self._shed_event_count,
                    "alert": alert,
                })
            except Exception:
                pass

    def _writer_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                self._drain_complete = True
                break
            try:
                envelope = self._persist_item(item)
                if envelope is not None and self._on_commit is not None:
                    try:
                        self._on_commit(envelope)
                    except Exception as exc:
                        logger.warning("on_commit fan-out error: %s", exc)
            except Exception as exc:
                self._handle_persistence_failure(item, f"sqlite_commit_failed: {exc}")
            finally:
                self._queue.task_done()

    def _persist_item(self, item: _JournalItem) -> Optional[UiEventEnvelope]:
        if self._write_conn is None:
            raise RuntimeError(self._last_persistence_error or "sqlite_connection_unavailable")

        conn = self._write_conn
        payload_json = json.dumps(item.payload, separators=(",", ":"), default=str)
        conn.execute("BEGIN IMMEDIATE")
        try:
            existing = conn.execute(
                "SELECT seq, exec_seq FROM ui_events WHERE event_id = ?",
                (item.event_id,),
            ).fetchone()
            if existing is not None:
                conn.execute("COMMIT")
                return None

            if item.execution_id:
                row_exec = conn.execute(
                    "SELECT COALESCE(MAX(exec_seq), 0) AS m FROM ui_events WHERE execution_id = ?",
                    (item.execution_id,),
                ).fetchone()
                next_exec_seq = int(row_exec["m"]) + 1 if row_exec else 1
            else:
                next_exec_seq = 0

            cur = conn.execute(
                """
                INSERT INTO ui_events (
                    exec_seq, event_id, execution_id, project_id, correlation_id,
                    causation_id, aggregate_id, aggregate_type, event_type,
                    event_category, source_subsystem, occurred_at, schema_version, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    next_exec_seq,
                    item.event_id,
                    item.execution_id,
                    item.project_id,
                    item.correlation_id,
                    item.causation_id,
                    item.aggregate_id,
                    item.aggregate_type,
                    item.event_type,
                    item.event_category,
                    item.source_subsystem,
                    item.occurred_at,
                    payload_json,
                ),
            )
            seq = int(cur.lastrowid)
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise

        with self._lock:
            self._last_confirmed_seq = max(self._last_confirmed_seq, seq)
            if item.execution_id:
                self._last_confirmed_exec_seq[item.execution_id] = next_exec_seq

        if seq % 1000 == 0:
            self._prune_retention()

        return UiEventEnvelope(
            schema_version=1,
            seq=seq,
            exec_seq=next_exec_seq,
            event_id=item.event_id,
            execution_id=item.execution_id,
            project_id=item.project_id,
            correlation_id=item.correlation_id,
            causation_id=item.causation_id,
            aggregate_id=item.aggregate_id,
            aggregate_type=item.aggregate_type,
            event_type=item.event_type,
            event_category=item.event_category,
            source_subsystem=item.source_subsystem,
            occurred_at=item.occurred_at,
            payload=item.payload,
        )

    def _prune_retention(self) -> None:
        if self._write_conn is None:
            return
        try:
            cutoff_dt = (datetime.now(timezone.utc) - timedelta(days=self._retention_days)).isoformat()
            self._write_conn.execute(
                """
                DELETE FROM ui_events WHERE seq IN (
                    SELECT seq FROM ui_events
                    WHERE occurred_at < ?
                    ORDER BY seq ASC LIMIT 1000
                )
                """,
                (cutoff_dt,),
            )
            row = self._write_conn.execute("SELECT COUNT(*) AS c FROM ui_events").fetchone()
            count = int(row["c"]) if row else 0
            if count > self._retention_max_events:
                excess = min(1000, count - self._retention_max_events)
                self._write_conn.execute(
                    "DELETE FROM ui_events WHERE seq IN (SELECT seq FROM ui_events ORDER BY seq ASC LIMIT ?)",
                    (excess,),
                )
        except Exception:
            pass

    def flush(self, timeout: float = 2.0) -> bool:
        """Wait for currently queued items to be committed."""
        deadline = datetime.now(timezone.utc).timestamp() + timeout
        while not self._queue.empty():
            if datetime.now(timezone.utc).timestamp() >= deadline:
                return False
            threading.Event().wait(0.01)
        # Wait one more cycle if writer is mid-commit
        self._queue.join() if self._queue.empty() else None
        return self._queue.empty()

    def drain_and_close(self, timeout: float = 3.0) -> bool:
        """Drain pending events up to timeout, close SQLite, and clean session marker if drained."""
        self._closed = True
        try:
            self._queue.put(None, timeout=0.5)
        except queue.Full:
            pass
        self._writer_thread.join(timeout=timeout)
        clean = self._drain_complete and self._queue.empty()
        if not clean:
            logger.error(
                "Incomplete shutdown drain (timeout=%.1fs); retaining active_journal_session.",
                timeout,
            )
        else:
            try:
                if self._session_marker_path.exists():
                    self._session_marker_path.unlink()
                    _fsync_dir(self._state_dir)
            except Exception:
                pass
        if self._write_conn is not None:
            try:
                self._write_conn.close()
            except Exception:
                pass
            self._write_conn = None
        return clean

    def max_seq(self) -> int:
        if not self._db_path.exists():
            return 0
        conn = self._open_connection(readonly=True)
        try:
            conn.execute("BEGIN DEFERRED")
            row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM ui_events").fetchone()
            conn.execute("COMMIT")
            return int(row["m"]) if row else 0
        finally:
            conn.close()

    def read_snapshot_events(
        self, execution_id: str
    ) -> Tuple[int, int, int, int, List[UiEventEnvelope], bool]:
        """Atomically read watermark W and all events <= W for execution_id under WAL BEGIN DEFERRED."""
        if not self._db_path.exists():
            return 0, 0, 0, 0, [], self.is_execution_incomplete(execution_id)
        conn = self._open_connection(readonly=True)
        try:
            conn.execute("BEGIN DEFERRED")
            g_row = conn.execute(
                "SELECT COALESCE(MIN(seq), 0) AS min_s, COALESCE(MAX(seq), 0) AS max_s FROM ui_events"
            ).fetchone()
            e_row = conn.execute(
                "SELECT COALESCE(MIN(exec_seq), 0) AS min_e, COALESCE(MAX(exec_seq), 0) AS max_e FROM ui_events WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
            w_seq = int(g_row["max_s"]) if g_row else 0
            min_seq = int(g_row["min_s"]) if g_row else 0
            w_exec = int(e_row["max_e"]) if e_row else 0
            min_exec = int(e_row["min_e"]) if e_row else 0

            rows = conn.execute(
                """
                SELECT * FROM ui_events
                WHERE execution_id = ? AND exec_seq <= ?
                ORDER BY exec_seq ASC
                """,
                (execution_id, w_exec),
            ).fetchall()
            h_row = conn.execute(
                "SELECT 1 FROM journal_health WHERE incomplete_history = 1 AND (execution_id = ? OR execution_id = '__global__') LIMIT 1",
                (execution_id,),
            ).fetchone()
            conn.execute("COMMIT")
            envelopes = [self._row_to_envelope(r) for r in rows]
            incomplete = bool(h_row) or self.is_execution_incomplete(execution_id)
            return w_seq, w_exec, min_seq, min_exec, envelopes, incomplete
        finally:
            conn.close()

    def query_replay(
        self,
        *,
        cursor_mode: str,
        after_cursor: int,
        execution_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Query replay events with exact retention boundary validation."""
        if not self._db_path.exists():
            if after_cursor > 0:
                return {"resync_required": True, "reason": "cursor_ahead_of_store", "min_seq": 0, "max_seq": 0, "events": []}
            return {"resync_required": False, "min_seq": 0, "max_seq": 0, "events": []}

        conn = self._open_connection(readonly=True)
        try:
            conn.execute("BEGIN DEFERRED")
            if cursor_mode == "execution":
                bounds = conn.execute(
                    "SELECT COALESCE(MIN(exec_seq), 0) AS min_c, COALESCE(MAX(exec_seq), 0) AS max_c FROM ui_events WHERE execution_id = ?",
                    (execution_id,),
                ).fetchone()
            else:
                bounds = conn.execute(
                    "SELECT COALESCE(MIN(seq), 0) AS min_c, COALESCE(MAX(seq), 0) AS max_c FROM ui_events"
                ).fetchone()

            min_ret = int(bounds["min_c"]) if bounds else 0
            max_ret = int(bounds["max_c"]) if bounds else 0

            if max_ret == 0:
                conn.execute("COMMIT")
                if after_cursor > 0:
                    return {"resync_required": True, "reason": "cursor_ahead_of_store", "min_seq": 0, "max_seq": 0, "events": []}
                return {"resync_required": False, "min_seq": 0, "max_seq": 0, "events": []}

            if after_cursor < min_ret - 1:
                conn.execute("COMMIT")
                return {"resync_required": True, "reason": "window_expired", "min_seq": min_ret, "max_seq": max_ret, "events": []}

            if after_cursor > max_ret:
                conn.execute("COMMIT")
                return {"resync_required": True, "reason": "cursor_ahead_of_store", "min_seq": min_ret, "max_seq": max_ret, "events": []}

            if cursor_mode == "execution":
                rows = conn.execute(
                    "SELECT * FROM ui_events WHERE execution_id = ? AND exec_seq > ? ORDER BY exec_seq ASC",
                    (execution_id, after_cursor),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ui_events WHERE seq > ? ORDER BY seq ASC",
                    (after_cursor,),
                ).fetchall()
            conn.execute("COMMIT")
            return {
                "resync_required": False,
                "min_seq": min_ret,
                "max_seq": max_ret,
                "events": [self._row_to_envelope(r) for r in rows],
            }
        finally:
            conn.close()

    def is_execution_incomplete(self, execution_id: Optional[str]) -> bool:
        with self._lock:
            if execution_id and execution_id in self._affected_executions:
                return True
            if "__global__" in self._affected_executions and self._observability_degraded:
                return True
        return False

    def verify_resumption_health(self) -> Tuple[bool, Optional[str]]:
        """Check SQLite write/commit health before allowing new execution resumption."""
        if not self._writer_thread.is_alive() or self._write_conn is None:
            return False, self._last_persistence_error or "journal_writer_unavailable"
        try:
            self._write_conn.execute("BEGIN IMMEDIATE")
            self._write_conn.execute("ROLLBACK")
            return True, None
        except Exception as exc:
            return False, str(exc)

    def clear_degraded_for_new_executions(self) -> Tuple[bool, Optional[str]]:
        """Archive sidecar and clear global degraded state after SQLite health is verified."""
        healthy, err = self.verify_resumption_health()
        if not healthy:
            return False, err
        with self._lock:
            self._observability_degraded = False
            self._last_persistence_error = None
            try:
                if self._sidecar_path.exists():
                    self._sidecar_path.unlink()
                    _fsync_dir(self._state_dir)
            except Exception as exc:
                return False, str(exc)
        return True, None

    def get_health_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "observability_degraded": self._observability_degraded,
                "degraded_since": self._degraded_since,
                "last_persistence_error": self._last_persistence_error,
                "shed_event_count": self._shed_event_count,
                "missing_event_count": self._missing_event_count,
                "persistence_failure_count": self._persistence_failure_count,
                "last_confirmed_seq": self._last_confirmed_seq,
                "affected_executions": sorted(self._affected_executions),
                "recent_alerts": list(self._failed_alerts),
                "startup_reconciliation_notes": list(self._startup_reconciliation_notes),
                "writer_alive": self._writer_thread.is_alive(),
                "queue_depth": self._queue.qsize(),
                "queue_maxsize": self._queue_maxsize,
            }

    @staticmethod
    def _row_to_envelope(row: sqlite3.Row) -> UiEventEnvelope:
        return UiEventEnvelope(
            schema_version=int(row["schema_version"]),
            seq=int(row["seq"]),
            exec_seq=int(row["exec_seq"]),
            event_id=str(row["event_id"]),
            execution_id=row["execution_id"],
            project_id=row["project_id"],
            correlation_id=row["correlation_id"],
            causation_id=row["causation_id"],
            aggregate_id=row["aggregate_id"],
            aggregate_type=row["aggregate_type"],
            event_type=str(row["event_type"]),
            event_category=str(row["event_category"]),
            source_subsystem=str(row["source_subsystem"]),
            occurred_at=str(row["occurred_at"]),
            payload=json.loads(row["payload_json"]),
        )


class UiEventSequencer:
    """Subscribes to CanonicalEventBus, redacts secrets, and feeds UiEventStore."""

    def __init__(self, canonical_bus: Any, store: UiEventStore) -> None:
        self._bus = canonical_bus
        self._store = store
        self._subscription_id: Optional[str] = None

    def start(self) -> str:
        if self._subscription_id is None:
            from autoforge_events.event_types import EventCategory
            from autoforge_event_platform.adapter.canonical_adapter import (
                CANONICAL_CATEGORY_TO_TRANSPORT,
                _IDENTITY_CATEGORIES,
            )

            supported_cats = [
                c for c in EventCategory
                if c in _IDENTITY_CATEGORIES or c in CANONICAL_CATEGORY_TO_TRANSPORT
            ]
            self._subscription_id = self._bus.subscribe(
                self.on_canonical_event,
                categories=supported_cats,
            )
        return self._subscription_id

    def stop(self) -> None:
        if self._subscription_id is not None:
            try:
                self._bus.unsubscribe(self._subscription_id)
            except Exception:
                pass
            self._subscription_id = None

    def on_canonical_event(self, event: DomainBaseEvent) -> None:
        meta = redact_secrets(dict(event.metadata or {}))
        proj_id = meta.get("project_id") or (str(event.aggregate_id) if event.aggregate_id else None)
        exec_id = meta.get("execution_id") or self._store.resolve_execution_id(proj_id)
        corr_id = (
            (str(event.correlation_id) if event.correlation_id else None)
            or meta.get("correlation_id")
            or self._store.resolve_correlation_id(proj_id)
        )
        source_subsystem = str(meta.get("source_subsystem") or "Kernel")
        event_type_val = event.event_type.value if hasattr(event.event_type, "value") else str(event.event_type)
        event_cat_val = event.event_category.value if hasattr(event.event_category, "value") else str(event.event_category)

        item = _JournalItem(
            event_id=str(event.event_id),
            execution_id=str(exec_id) if exec_id else None,
            project_id=str(proj_id) if proj_id else None,
            correlation_id=str(corr_id) if corr_id else None,
            causation_id=str(event.causation_id) if event.causation_id else None,
            aggregate_id=str(event.aggregate_id) if event.aggregate_id else None,
            aggregate_type=event.aggregate_type,
            event_type=event_type_val,
            event_category=event_cat_val,
            source_subsystem=source_subsystem,
            occurred_at=event.occurred_at.isoformat(),
            payload=meta,
            critical=is_critical_event(event_type_val, meta),
        )
        self._store.enqueue(item)

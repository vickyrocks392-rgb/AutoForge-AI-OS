"""
Execution Dependency Graph & Automatic Dependency Discovery (Phase 3).

Discovers and records dependencies from actual worker execution activity:
- Reading source files
- Reading artifacts
- Consuming upstream worker outputs
- Receiving decisions or assumptions in task context
- Using discovery evidence, configs, or interfaces
- Deriving subsequent decisions from earlier results

Maintains explicit provenance (DIRECTLY_OBSERVED, INHERITED, INFERRED, UNKNOWN),
content-hashed entity versioning (CURRENT, SUPERSEDED, INVALIDATED, UNKNOWN,
REVALIDATED), and deterministic BFS traversal for direct and transitive impact
analysis.
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_content_hash(content: Any) -> str:
    """Compute a stable SHA-256 content hash for an artifact, file, or decision."""
    if isinstance(content, bytes):
        raw = content
    elif isinstance(content, str):
        raw = content.encode("utf-8", errors="replace")
    else:
        import json
        raw = json.dumps(content, sort_keys=True, default=str).encode("utf-8", errors="replace")
    return hashlib.sha256(raw).hexdigest()


class DependencyType(str, Enum):
    READS_SOURCE_FILE = "reads_source_file"
    READS_ARTIFACT = "reads_artifact"
    CONSUMES_WORKER_OUTPUT = "consumes_worker_output"
    RECEIVES_DECISION = "receives_decision"
    RECEIVES_ASSUMPTION = "receives_assumption"
    USES_DISCOVERY_EVIDENCE = "uses_discovery_evidence"
    USES_CONFIG_OR_INTERFACE = "uses_config_or_interface"
    DERIVED_FROM_RESULT = "derived_from_result"


class DependencyProvenanceKind(str, Enum):
    DIRECTLY_OBSERVED = "directly_observed"
    INHERITED = "inherited"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class EntityLifecycleStatus(str, Enum):
    CURRENT = "current"
    SUPERSEDED = "superseded"
    INVALIDATED = "invalidated"
    UNKNOWN = "unknown"
    REVALIDATED = "revalidated"


class VersionedEntity(BaseModel):
    """A versioned entity (source file, artifact, decision, assumption, or task output)."""

    entity_id: str = Field(..., min_length=1)
    entity_type: str = Field(default="artifact")
    version: int = Field(default=1, ge=1)
    content_hash: str = Field(default="")
    status: EntityLifecycleStatus = Field(default=EntityLifecycleStatus.CURRENT)
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DependencyRecord(BaseModel):
    """Immutable record of a discovered dependency edge: source_entity -> dependent_entity."""

    dependency_id: str = Field(default_factory=lambda: f"dep_{uuid.uuid4().hex[:12]}")
    source_entity: str = Field(..., min_length=1)
    dependent_entity: str = Field(..., min_length=1)
    dependency_type: DependencyType
    referenced_artifact_or_assumption: str = Field(default="")
    version: int = Field(default=1, ge=1)
    content_hash: str = Field(default="")
    provenance: DependencyProvenanceKind = Field(default=DependencyProvenanceKind.DIRECTLY_OBSERVED)
    created_at: datetime = Field(default_factory=_utc_now)
    workflow_id: str | None = Field(default=None)
    task_id: str | None = Field(default=None)
    worker_id: str | None = Field(default=None)
    evidence: dict[str, Any] = Field(default_factory=dict)


class ImpactAnalysisReport(BaseModel):
    """Result of traversing direct and transitive dependents of an invalidated entity."""

    invalidated_entity_id: str
    invalidated_version: int | None = None
    direct_dependents: list[str] = Field(default_factory=list)
    transitive_dependents: list[str] = Field(default_factory=list)
    affected_tasks: list[str] = Field(default_factory=list)
    affected_workers: list[str] = Field(default_factory=list)
    task_states: dict[str, str] = Field(default_factory=dict)  # task_id -> pending|running|completed|unknown
    stale_context_tasks: list[str] = Field(default_factory=list)
    affected_dependency_ids: list[str] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    analyzed_at: datetime = Field(default_factory=_utc_now)


class ExecutionDependencyGraph:
    """
    Thread-safe execution dependency graph with content-hashed versioning,
    provenance tracking, and deterministic BFS traversal.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entities: dict[str, VersionedEntity] = {}
        self._edges: dict[str, DependencyRecord] = {}
        # Adjacency indices: source_entity -> list[dependency_id]
        self._outgoing: dict[str, list[str]] = {}
        # Reverse index: dependent_entity -> list[dependency_id]
        self._incoming: dict[str, list[str]] = {}
        # Dedup index: (source, dependent, dep_type, version) -> dependency_id
        self._dedup: dict[tuple[str, str, str, int], str] = {}
        # Task/worker metadata for impact analysis
        self._entity_to_task: dict[str, str] = {}
        self._entity_to_worker: dict[str, str] = {}

    # ── Entity & Version Management ───────────────────────────────────────────

    def register_entity(
        self,
        entity_id: str,
        *,
        entity_type: str = "artifact",
        content: Any = None,
        content_hash: str | None = None,
        status: EntityLifecycleStatus = EntityLifecycleStatus.CURRENT,
        task_id: str | None = None,
        worker_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> VersionedEntity:
        """Register or update a versioned entity using content hashes."""
        resolved_hash = content_hash or (compute_content_hash(content) if content is not None else "")
        with self._lock:
            if task_id:
                self._entity_to_task[entity_id] = task_id
            if worker_id:
                self._entity_to_worker[entity_id] = worker_id

            existing = self._entities.get(entity_id)
            if existing is None:
                ent = VersionedEntity(
                    entity_id=entity_id,
                    entity_type=entity_type,
                    version=1,
                    content_hash=resolved_hash,
                    status=status,
                    metadata=dict(metadata or {}),
                )
                self._entities[entity_id] = ent
                return ent

            # Only bump version if content hash actually changed (or explicit status change)
            if resolved_hash and existing.content_hash and resolved_hash != existing.content_hash:
                updated = existing.model_copy(
                    update={
                        "version": existing.version + 1,
                        "content_hash": resolved_hash,
                        "status": status,
                        "updated_at": _utc_now(),
                        "metadata": {**existing.metadata, **(metadata or {})},
                    }
                )
                self._entities[entity_id] = updated
                return updated

            if status != existing.status or metadata:
                updated = existing.model_copy(
                    update={
                        "status": status,
                        "updated_at": _utc_now(),
                        "metadata": {**existing.metadata, **(metadata or {})},
                    }
                )
                self._entities[entity_id] = updated
                return updated

            return existing

    def get_entity(self, entity_id: str) -> VersionedEntity | None:
        with self._lock:
            return self._entities.get(entity_id)

    def set_entity_status(
        self,
        entity_id: str,
        status: EntityLifecycleStatus,
        *,
        bump_version: bool = False,
        new_content_hash: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> VersionedEntity:
        with self._lock:
            existing = self._entities.get(entity_id)
            if existing is None:
                ent = VersionedEntity(
                    entity_id=entity_id,
                    version=1,
                    content_hash=new_content_hash or "",
                    status=status,
                    metadata=dict(metadata or {}),
                )
                self._entities[entity_id] = ent
                return ent
            next_ver = existing.version + 1 if bump_version else existing.version
            merged_meta = {**existing.metadata, **(metadata or {})}
            updated = existing.model_copy(
                update={
                    "version": next_ver,
                    "content_hash": new_content_hash if new_content_hash is not None else existing.content_hash,
                    "status": status,
                    "updated_at": _utc_now(),
                    "metadata": merged_meta,
                }
            )
            self._entities[entity_id] = updated
            return updated

    # ── Dependency Recording ──────────────────────────────────────────────────

    def record_dependency(
        self,
        *,
        source_entity: str,
        dependent_entity: str,
        dependency_type: DependencyType,
        referenced_artifact_or_assumption: str = "",
        version: int | None = None,
        content_hash: str = "",
        provenance: DependencyProvenanceKind = DependencyProvenanceKind.DIRECTLY_OBSERVED,
        workflow_id: str | uuid.UUID | None = None,
        task_id: str | None = None,
        worker_id: str | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> DependencyRecord:
        """Record a dependency edge between source_entity and dependent_entity."""
        if not source_entity or not dependent_entity:
            raise ValueError("source_entity and dependent_entity must be non-empty")

        with self._lock:
            src_ent = self._entities.get(source_entity)
            if src_ent is None:
                src_ent = self.register_entity(
                    source_entity,
                    content_hash=content_hash,
                    status=EntityLifecycleStatus.UNKNOWN if provenance == DependencyProvenanceKind.UNKNOWN else EntityLifecycleStatus.CURRENT,
                )
            resolved_ver = version if version is not None else src_ent.version
            resolved_hash = content_hash or src_ent.content_hash

            if task_id:
                self._entity_to_task[dependent_entity] = task_id
            if worker_id:
                self._entity_to_worker[dependent_entity] = worker_id

            dedup_key = (source_entity, dependent_entity, dependency_type.value, resolved_ver)
            if dedup_key in self._dedup:
                return self._edges[self._dedup[dedup_key]]

            rec = DependencyRecord(
                source_entity=source_entity,
                dependent_entity=dependent_entity,
                dependency_type=dependency_type,
                referenced_artifact_or_assumption=referenced_artifact_or_assumption or source_entity,
                version=resolved_ver,
                content_hash=resolved_hash,
                provenance=provenance,
                workflow_id=str(workflow_id) if workflow_id is not None else None,
                task_id=task_id,
                worker_id=worker_id,
                evidence=dict(evidence or {}),
            )
            self._edges[rec.dependency_id] = rec
            self._outgoing.setdefault(source_entity, []).append(rec.dependency_id)
            self._incoming.setdefault(dependent_entity, []).append(rec.dependency_id)
            self._dedup[dedup_key] = rec.dependency_id
            return rec

    def record_context_dependencies(
        self,
        *,
        task_id: str,
        worker_id: str | None = None,
        workflow_id: str | uuid.UUID | None = None,
        file_contents: dict[str, str] | None = None,
        selected_context_items: list[Any] | None = None,
        upstream_outputs: dict[str, Any] | None = None,
        decisions: list[str] | None = None,
        assumptions: list[str] | None = None,
        discovery_evidence: list[str] | None = None,
        configs: list[str] | None = None,
    ) -> list[DependencyRecord]:
        """Automatically record all dependencies observed during context delivery."""
        recorded: list[DependencyRecord] = []
        dep_entity = f"task:{task_id}"
        self.register_entity(dep_entity, entity_type="task", task_id=task_id, worker_id=worker_id)

        if file_contents:
            for path, content in file_contents.items():
                src_id = f"file:{path}"
                self.register_entity(src_id, entity_type="source_file", content=content)
                recorded.append(
                    self.record_dependency(
                        source_entity=src_id,
                        dependent_entity=dep_entity,
                        dependency_type=DependencyType.READS_SOURCE_FILE,
                        referenced_artifact_or_assumption=path,
                        provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                        workflow_id=workflow_id,
                        task_id=task_id,
                        worker_id=worker_id,
                        evidence={"path": path, "bytes": len(content)},
                    )
                )

        if selected_context_items:
            for item in selected_context_items:
                item_id = (
                    getattr(item, "context_id", None)
                    or getattr(item, "item_id", None)
                    or (item.get("context_id") or item.get("item_id") if isinstance(item, dict) else None)
                )
                item_cat = getattr(item, "category", None) or (item.get("category") if isinstance(item, dict) else None)
                item_src = getattr(item, "source", None) or (item.get("source") if isinstance(item, dict) else None)
                item_content = getattr(item, "content", None) or (item.get("content") if isinstance(item, dict) else "")
                if not item_id:
                    continue
                src_id = f"context:{item_id}"
                self.register_entity(
                    src_id,
                    entity_type=str(getattr(item_cat, "value", item_cat) or "context_item"),
                    content=str(item_content),
                )
                dep_type = DependencyType.READS_ARTIFACT
                if str(getattr(item_src, "value", item_src) or "").lower() == "knowledge":
                    dep_type = DependencyType.USES_DISCOVERY_EVIDENCE
                recorded.append(
                    self.record_dependency(
                        source_entity=src_id,
                        dependent_entity=dep_entity,
                        dependency_type=dep_type,
                        referenced_artifact_or_assumption=str(item_id),
                        provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                        workflow_id=workflow_id,
                        task_id=task_id,
                        worker_id=worker_id,
                        evidence={"context_item_id": str(item_id)},
                    )
                )

        if upstream_outputs:
            for up_task_id, up_val in upstream_outputs.items():
                src_id = f"task:{up_task_id}"
                self.register_entity(src_id, entity_type="worker_output", content=up_val, task_id=up_task_id)
                recorded.append(
                    self.record_dependency(
                        source_entity=src_id,
                        dependent_entity=dep_entity,
                        dependency_type=DependencyType.CONSUMES_WORKER_OUTPUT,
                        referenced_artifact_or_assumption=up_task_id,
                        provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                        workflow_id=workflow_id,
                        task_id=task_id,
                        worker_id=worker_id,
                        evidence={"upstream_task_id": up_task_id},
                    )
                )

        for dec_id in decisions or []:
            src_id = f"decision:{dec_id}"
            self.register_entity(src_id, entity_type="decision", content=dec_id)
            recorded.append(
                self.record_dependency(
                    source_entity=src_id,
                    dependent_entity=dep_entity,
                    dependency_type=DependencyType.RECEIVES_DECISION,
                    referenced_artifact_or_assumption=dec_id,
                    provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                    workflow_id=workflow_id,
                    task_id=task_id,
                    worker_id=worker_id,
                    evidence={"decision_id": dec_id},
                )
            )

        for assump_id in assumptions or []:
            src_id = f"assumption:{assump_id}"
            self.register_entity(src_id, entity_type="assumption", content=assump_id)
            recorded.append(
                self.record_dependency(
                    source_entity=src_id,
                    dependent_entity=dep_entity,
                    dependency_type=DependencyType.RECEIVES_ASSUMPTION,
                    referenced_artifact_or_assumption=assump_id,
                    provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                    workflow_id=workflow_id,
                    task_id=task_id,
                    worker_id=worker_id,
                    evidence={"assumption_id": assump_id},
                )
            )

        for ev_id in discovery_evidence or []:
            src_id = f"evidence:{ev_id}"
            self.register_entity(src_id, entity_type="evidence", content=ev_id)
            recorded.append(
                self.record_dependency(
                    source_entity=src_id,
                    dependent_entity=dep_entity,
                    dependency_type=DependencyType.USES_DISCOVERY_EVIDENCE,
                    referenced_artifact_or_assumption=ev_id,
                    provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                    workflow_id=workflow_id,
                    task_id=task_id,
                    worker_id=worker_id,
                    evidence={"evidence_id": ev_id},
                )
            )

        for cfg_id in configs or []:
            src_id = f"config:{cfg_id}"
            self.register_entity(src_id, entity_type="config", content=cfg_id)
            recorded.append(
                self.record_dependency(
                    source_entity=src_id,
                    dependent_entity=dep_entity,
                    dependency_type=DependencyType.USES_CONFIG_OR_INTERFACE,
                    referenced_artifact_or_assumption=cfg_id,
                    provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                    workflow_id=workflow_id,
                    task_id=task_id,
                    worker_id=worker_id,
                    evidence={"config_id": cfg_id},
                )
            )

        return recorded

    # ── Traversal & Impact Analysis ───────────────────────────────────────────

    def get_direct_dependents(self, entity_id: str) -> list[DependencyRecord]:
        with self._lock:
            return [self._edges[eid] for eid in self._outgoing.get(entity_id, [])]

    def get_dependencies_of(self, dependent_entity: str) -> list[DependencyRecord]:
        with self._lock:
            return [self._edges[eid] for eid in self._incoming.get(dependent_entity, [])]

    def get_transitive_dependents(self, entity_id: str) -> list[DependencyRecord]:
        """Deterministic BFS traversal of all direct and transitive dependents."""
        with self._lock:
            visited_nodes: set[str] = {entity_id}
            queue: deque[str] = deque([entity_id])
            result: list[DependencyRecord] = []
            while queue:
                curr = queue.popleft()
                for edge_id in self._outgoing.get(curr, []):
                    edge = self._edges[edge_id]
                    result.append(edge)
                    if edge.dependent_entity not in visited_nodes:
                        visited_nodes.add(edge.dependent_entity)
                        queue.append(edge.dependent_entity)
            return result

    def get_transitive_dependent_entities(self, entity_id: str) -> list[str]:
        """Return unique entity IDs directly or transitively dependent on `entity_id`."""
        with self._lock:
            return list(dict.fromkeys(e.dependent_entity for e in self.get_transitive_dependents(entity_id)))

    def get_upstream_dependencies(self, entity_id: str) -> list[str]:
        """Deterministic reverse BFS returning all upstream entity IDs `entity_id` depends on."""
        with self._lock:
            visited_nodes: set[str] = {entity_id}
            queue: deque[str] = deque([entity_id])
            result: list[str] = []
            while queue:
                curr = queue.popleft()
                for edge_id in self._incoming.get(curr, []):
                    src = self._edges[edge_id].source_entity
                    if src not in visited_nodes:
                        visited_nodes.add(src)
                        result.append(src)
                        queue.append(src)
            return result

    def analyze_impact(
        self,
        entity_id: str,
        *,
        task_status_lookup: dict[str, str] | None = None,
        stale_context_checker: Any | None = None,
    ) -> ImpactAnalysisReport:
        """Analyze direct and transitive impact of invalidating `entity_id`."""
        with self._lock:
            ent = self._entities.get(entity_id)
            direct_edges = self.get_direct_dependents(entity_id)
            all_edges = self.get_transitive_dependents(entity_id)

            direct_deps = list(dict.fromkeys(e.dependent_entity for e in direct_edges))
            transitive_deps = list(dict.fromkeys(e.dependent_entity for e in all_edges))
            dep_ids = [e.dependency_id for e in all_edges]

            tasks: list[str] = []
            workers: list[str] = []
            task_states: dict[str, str] = {}
            stale_tasks: list[str] = []
            uncertainty_notes: list[str] = []

            if ent is None:
                uncertainty_notes.append(f"Entity '{entity_id}' is not registered; coverage may be incomplete.")

            for e in all_edges:
                if e.provenance in (DependencyProvenanceKind.INFERRED, DependencyProvenanceKind.UNKNOWN):
                    uncertainty_notes.append(
                        f"Edge {e.dependency_id} ({e.source_entity} -> {e.dependent_entity}) has provenance '{e.provenance.value}'."
                    )
                t_id = e.task_id or self._entity_to_task.get(e.dependent_entity)
                if not t_id and e.dependent_entity.startswith("task:"):
                    t_id = e.dependent_entity.split("task:", 1)[1]
                if t_id and t_id not in tasks:
                    tasks.append(t_id)
                    status = (task_status_lookup or {}).get(t_id, "unknown")
                    task_states[t_id] = status
                    if stale_context_checker is not None:
                        try:
                            if stale_context_checker(t_id, entity_id):
                                stale_tasks.append(t_id)
                        except Exception:
                            pass
                w_id = e.worker_id or self._entity_to_worker.get(e.dependent_entity)
                if w_id and w_id not in workers:
                    workers.append(w_id)

            return ImpactAnalysisReport(
                invalidated_entity_id=entity_id,
                invalidated_version=ent.version if ent else None,
                direct_dependents=direct_deps,
                transitive_dependents=transitive_deps,
                affected_tasks=tasks,
                affected_workers=workers,
                task_states=task_states,
                stale_context_tasks=stale_tasks,
                affected_dependency_ids=dep_ids,
                uncertainty_notes=uncertainty_notes,
            )

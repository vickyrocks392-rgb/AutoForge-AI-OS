"""
Targeted Invalidation & In-Flight Context Refresh (Phase 4).

Propagates entity invalidations through the CanonicalEventBus using the
ExecutionDependencyGraph so ONLY affected tasks/workers are notified.
Handles duplicate events, out-of-order events, in-flight stale context
marking, safe checkpoint preservation, selective context refresh, and
revalidation.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from autoforge_events.invalidation_events import (
    ContextRefreshed,
    EntityInvalidated,
    EntityRevalidated,
)
from autoforge_execution.dependency_graph import (
    DependencyProvenanceKind,
    DependencyType,
    EntityLifecycleStatus,
    ExecutionDependencyGraph,
    ImpactAnalysisReport,
)

logger = logging.getLogger("autoforge.execution.invalidation")


@dataclass
class TargetedInvalidationNotice:
    """Actionable notice delivered only to an affected worker/task."""

    entity_id: str
    reason: str
    previous_version: int
    new_version: int | None
    affected_parts: list[str]
    evidence: dict[str, Any]
    recommended_action: str  # "stop" | "reconsider" | "continue"
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class InFlightCancellationToken:
    """Thread-safe, idempotent cancellation token bound to an InFlightWorkHandle.

    Supports registering synchronous abort callbacks (e.g. closing an in-flight
    HTTP socket) so worker invalidation can immediately abort active requests.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._acknowledged = False
        self._reason = ""
        self._abort_callbacks: list[Callable[[], None]] = []

    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def cancel(self, reason: str = "") -> bool:
        """Idempotently mark cancelled and invoke registered abort callbacks."""
        with self._lock:
            first_transition = not self._cancelled
            self._cancelled = True
            if reason and not self._reason:
                self._reason = reason
            callbacks = list(self._abort_callbacks) if first_transition else []
        for cb in callbacks:
            try:
                cb()
            except Exception:
                pass
        return first_transition

    def acknowledge(self) -> None:
        with self._lock:
            self._acknowledged = True

    def reset(self) -> None:
        """Reset token for a new replanning iteration after invalidation reconciliation."""
        with self._lock:
            self._cancelled = False
            self._acknowledged = False
            self._reason = ""
            self._abort_callbacks.clear()

    def clear_callbacks(self) -> None:
        with self._lock:
            self._abort_callbacks.clear()

    def register_abort_callback(self, cb: Callable[[], None]) -> Callable[[], None]:
        """Register an abort callback; invokes immediately if already cancelled."""
        already_cancelled = False
        with self._lock:
            if self._cancelled:
                already_cancelled = True
            else:
                self._abort_callbacks.append(cb)
        if already_cancelled:
            try:
                cb()
            except Exception:
                pass

        def _unregister() -> None:
            with self._lock:
                try:
                    self._abort_callbacks.remove(cb)
                except ValueError:
                    pass

        return _unregister


@dataclass
class InFlightWorkHandle:
    """Tracks an actively running worker/task for safe stale-context handling."""

    task_id: str
    worker_id: str
    context: Any
    checkpoint_callback: Callable[[], dict[str, Any]] | None = None
    refresh_callback: Callable[[TargetedInvalidationNotice], list[str]] | None = None
    notices: list[TargetedInvalidationNotice] = field(default_factory=list)
    consumed_count: int = 0
    stale_entities: set[str] = field(default_factory=set)
    preserved_artifacts: list[str] = field(default_factory=list)
    interrupted: bool = False
    cancellation_token: InFlightCancellationToken = field(default_factory=InFlightCancellationToken)


@dataclass
class ContextRevalidationResult:
    """Outcome of reconciling invalidated dependencies against an ExecutionContext."""

    consumed_entities: list[str] = field(default_factory=list)
    refreshed_items: list[str] = field(default_factory=list)
    invalidated_items: list[str] = field(default_factory=list)
    unresolvable_entities: list[str] = field(default_factory=list)
    can_safely_continue: bool = True
    reason: str = ""


def _validate_revalidation_evidence_provenance(
    *,
    upstream_entity_id: str | None,
    upstream_version: Any,
    derived_entity_id: str | None,
    expected_upstream_entity_id: str,
    expected_derived_entity_id: str,
    refreshed_value: Any,
    dependency_graph: ExecutionDependencyGraph | None,
) -> tuple[bool, Any]:
    """Strictly verify that revalidation evidence matches the current upstream entity & version.

    Fails closed when provenance is missing, incomplete, stale, or mismatched.
    """
    if refreshed_value is None:
        return False, None
    if dependency_graph is None:
        return False, None
    if not upstream_entity_id or upstream_entity_id != expected_upstream_entity_id:
        return False, None
    if derived_entity_id is not None and derived_entity_id != expected_derived_entity_id:
        return False, None
    if not isinstance(upstream_version, int) or isinstance(upstream_version, bool):
        return False, None

    root_ent = dependency_graph.get_entity(upstream_entity_id)
    if root_ent is None:
        return False, None
    if root_ent.version != upstream_version:
        return False, None

    return True, refreshed_value


def _resolve_derived_upstream_replacement(
    up_entity: str,
    up_tid: str,
    notice: TargetedInvalidationNotice | None,
    dependency_graph: ExecutionDependencyGraph | None,
    context: Any,
) -> tuple[bool, Any]:
    """Strictly check concrete, version-bound, independently scoped evidence for a derived upstream output.

    Never treats a root assumption/config/decision replacement as revalidating a derived output.
    Fails closed if provenance (upstream_entity_id, upstream_version, derived_entity_id) is missing,
    mismatched, or stale relative to the upstream entity's current version in the dependency graph.
    """
    expected_upstream_id = notice.entity_id if notice is not None else ""
    ev = dict(notice.evidence) if notice is not None else {}

    def _check_candidate(candidate: Any) -> tuple[bool, Any]:
        if not isinstance(candidate, dict):
            # Fail closed on raw un-provenanced values (no upstream_entity_id/version binding)
            return False, None
        return _validate_revalidation_evidence_provenance(
            upstream_entity_id=candidate.get("upstream_entity_id"),
            upstream_version=candidate.get("upstream_version"),
            derived_entity_id=candidate.get("derived_entity_id"),
            expected_upstream_entity_id=expected_upstream_id,
            expected_derived_entity_id=up_entity,
            refreshed_value=candidate.get("refreshed_value"),
            dependency_graph=dependency_graph,
        )

    for map_key in ("refreshed_upstream_outputs", "replacements"):
        mapping = ev.get(map_key)
        if isinstance(mapping, dict):
            for key in (up_entity, up_tid):
                if key in mapping:
                    ok, val = _check_candidate(mapping[key])
                    if ok:
                        return True, val

    # Accept a REVALIDATED graph entity ONLY when its stored provenance matches the current upstream version
    if dependency_graph is not None:
        ent = dependency_graph.get_entity(up_entity)
        if ent is not None and ent.status == EntityLifecycleStatus.REVALIDATED:
            meta = ent.metadata or {}
            reval_ev = meta.get("revalidation_evidence") if isinstance(meta.get("revalidation_evidence"), dict) else {}
            ok, val = _validate_revalidation_evidence_provenance(
                upstream_entity_id=meta.get("upstream_entity_id") or reval_ev.get("upstream_entity_id"),
                upstream_version=meta.get("upstream_version") if meta.get("upstream_version") is not None else reval_ev.get("upstream_version"),
                derived_entity_id=meta.get("derived_entity_id") or reval_ev.get("derived_entity_id"),
                expected_upstream_entity_id=expected_upstream_id,
                expected_derived_entity_id=up_entity,
                refreshed_value=meta.get("refreshed_value") if meta.get("refreshed_value") is not None else reval_ev.get("refreshed_value"),
                dependency_graph=dependency_graph,
            )
            if ok:
                return True, val

    reval_sources = (getattr(context, "metadata", None) or {}).get("revalidation_sources")
    if isinstance(reval_sources, dict):
        for key in (up_entity, up_tid):
            if key in reval_sources:
                ok, val = _check_candidate(reval_sources[key])
                if ok:
                    return True, val

    return False, None


def _resolve_replacement_from_notice(
    entity_id: str,
    key: str,
    notice: TargetedInvalidationNotice | None,
    dependency_graph: ExecutionDependencyGraph | None,
    context: Any,
) -> tuple[bool, Any]:
    """Return (found, replacement_value) from explicit evidence, revalidated graph, or revalidation_sources."""
    if entity_id.startswith("task:"):
        return _resolve_derived_upstream_replacement(entity_id, key, notice, dependency_graph, context)

    ev = dict(notice.evidence) if notice is not None else {}
    # 1. Explicit replacement in notice.evidence
    for ev_key in ("replacement_value", "replacement_assumption", "replacement_decision", "replacement_config"):
        if ev_key in ev and ev[ev_key] is not None:
            return True, ev[ev_key]
    for map_key in ("refreshed_assumptions", "refreshed_decisions", "refreshed_configs", "refreshed_upstream_outputs", "replacements"):
        mapping = ev.get(map_key)
        if isinstance(mapping, dict):
            if entity_id in mapping:
                return True, mapping[entity_id]
            if key in mapping:
                return True, mapping[key]

    # 2. Revalidated entity in dependency_graph
    if dependency_graph is not None:
        ent = dependency_graph.get_entity(entity_id)
        if ent is not None and ent.status == EntityLifecycleStatus.REVALIDATED:
            if "refreshed_value" in ent.metadata:
                return True, ent.metadata["refreshed_value"]
            return True, key

    # 3. Explicit revalidation_sources on context.metadata
    reval_sources = (getattr(context, "metadata", None) or {}).get("revalidation_sources")
    if isinstance(reval_sources, dict):
        if entity_id in reval_sources:
            return True, reval_sources[entity_id]
        if key in reval_sources:
            return True, reval_sources[key]

    return False, None


def reconcile_invalidated_context(
    context: Any,
    notices: list[TargetedInvalidationNotice],
    *,
    dependency_graph: ExecutionDependencyGraph | None = None,
    workspace_root: Any | None = None,
    invalidation_coordinator: Any | None = None,
) -> ContextRevalidationResult:
    """
    Safely refresh or invalidate ONLY the affected entries on ``context``
    without fabricating replacement context or disturbing unrelated valid state.
    When ``can_safely_continue`` is True, atomically registers newly adopted
    replacement dependency edges in ``dependency_graph``.
    """
    if not notices:
        return ContextRevalidationResult(can_safely_continue=True)

    result = ContextRevalidationResult()
    adopted_edges: list[tuple[str, DependencyType, str, str]] = []  # (new_src, dep_type, ref_label, old_src)
    input_data = getattr(context, "input_data", None)
    if not isinstance(input_data, dict):
        input_data = {}
        if hasattr(context, "input_data"):
            context.input_data = input_data

    file_contents = getattr(context, "file_contents", None)
    selected_items = getattr(context, "selected_context_items", None)
    metadata = getattr(context, "metadata", None)
    if not isinstance(metadata, dict):
        metadata = {}
        if hasattr(context, "metadata"):
            context.metadata = metadata

    consumed_log = metadata.setdefault("consumed_invalidations", [])
    stale_list = metadata.get("stale_dependencies")
    if not isinstance(stale_list, list):
        stale_list = []

    for notice in notices:
        entity_id = notice.entity_id
        if entity_id not in result.consumed_entities:
            result.consumed_entities.append(entity_id)

        refreshed_for_entity: list[str] = []
        unresolvable = False

        if entity_id.startswith("file:"):
            rel_path = entity_id.split("file:", 1)[1]
            root_path = workspace_root or getattr(context, "workspace_root", None)
            refreshed_text: str | None = None
            path_rejected = False
            if not rel_path:
                path_rejected = True
            else:
                from pathlib import Path
                rel_p = Path(rel_path)
                if rel_p.is_absolute():
                    path_rejected = True
                elif root_path is not None:
                    try:
                        resolved_root = Path(root_path).resolve()
                        resolved_candidate = (resolved_root / rel_p).resolve()
                        if not resolved_candidate.is_relative_to(resolved_root):
                            path_rejected = True
                        elif resolved_candidate.is_file():
                            refreshed_text = resolved_candidate.read_text(encoding="utf-8")
                    except OSError:
                        refreshed_text = None
            if not path_rejected and refreshed_text is not None and isinstance(file_contents, dict):
                file_contents[rel_path] = refreshed_text
                refreshed_for_entity.append(entity_id)
            else:
                if isinstance(file_contents, dict) and rel_path in file_contents:
                    file_contents.pop(rel_path, None)
                    result.invalidated_items.append(entity_id)
                unresolvable = True

        elif entity_id.startswith("task:"):
            up_tid = entity_id.split("task:", 1)[1]
            upstream = input_data.get("upstream_outputs")
            found, replacement = _resolve_replacement_from_notice(
                entity_id, up_tid, notice, dependency_graph, context
            )
            if found:
                if isinstance(upstream, dict):
                    upstream[up_tid] = replacement
                refreshed_for_entity.append(entity_id)
            else:
                if isinstance(upstream, dict) and up_tid in upstream:
                    upstream.pop(up_tid, None)
                    result.invalidated_items.append(entity_id)
                unresolvable = True

        elif entity_id.startswith(("assumption:", "decision:", "config:")):
            prefix, key = entity_id.split(":", 1)
            field_map = {
                "assumption": "assumptions",
                "decision": "decisions",
                "config": "configs",
            }
            target_field = field_map[prefix]
            existing_val = input_data.get(target_field)

            # Check whether this context directly holds the invalidated entity
            directly_holds = False
            if isinstance(existing_val, list) and key in existing_val:
                directly_holds = True
            elif isinstance(existing_val, dict) and key in existing_val:
                directly_holds = True

            # Remove stale selected_context_items matching this entity/key
            if isinstance(selected_items, list):
                before_len = len(selected_items)
                context.selected_context_items = [
                    it for it in selected_items
                    if (getattr(it, "context_id", None) or getattr(it, "item_id", None)) not in (entity_id, key)
                ]
                if len(context.selected_context_items) < before_len:
                    directly_holds = True
                selected_items = context.selected_context_items

            # Only replace/require direct replacement on contexts that directly hold this entity
            if directly_holds:
                found, replacement = _resolve_replacement_from_notice(
                    entity_id, key, notice, dependency_graph, context
                )
                if found:
                    if isinstance(existing_val, list):
                        new_list = [x for x in existing_val if x != key]
                        if replacement not in new_list:
                            new_list.append(replacement)
                        input_data[target_field] = new_list
                    elif isinstance(existing_val, dict):
                        existing_val.pop(key, None)
                        existing_val[str(replacement)] = replacement
                    else:
                        input_data[target_field] = [replacement]
                    refreshed_for_entity.append(entity_id)
                    dep_type_map = {
                        "assumption": DependencyType.RECEIVES_ASSUMPTION,
                        "decision": DependencyType.RECEIVES_DECISION,
                        "config": DependencyType.USES_CONFIG_OR_INTERFACE,
                    }
                    new_src_id = f"{prefix}:{replacement}"
                    adopted_edges.append((new_src_id, dep_type_map[prefix], str(replacement), entity_id))
                else:
                    if isinstance(existing_val, list) and key in existing_val:
                        input_data[target_field] = [x for x in existing_val if x != key]
                        result.invalidated_items.append(entity_id)
                    elif isinstance(existing_val, dict) and key in existing_val:
                        existing_val.pop(key, None)
                        result.invalidated_items.append(entity_id)
                    unresolvable = True
            else:
                # Context does not directly hold this entity; check if it holds derived upstream_outputs below
                # If no derived upstream_outputs match either, still check direct replacement evidence
                found_direct, _ = _resolve_replacement_from_notice(
                    entity_id, key, notice, dependency_graph, context
                )
                has_upstream = isinstance(input_data.get("upstream_outputs"), dict) and bool(input_data.get("upstream_outputs"))
                if not found_direct and not has_upstream:
                    unresolvable = True

        elif entity_id.startswith("context:"):
            cid = entity_id.split("context:", 1)[1]
            if isinstance(selected_items, list):
                before_len = len(selected_items)
                context.selected_context_items = [
                    it for it in selected_items
                    if (getattr(it, "context_id", None) or getattr(it, "item_id", None)) != cid
                ]
                if len(context.selected_context_items) < before_len:
                    result.invalidated_items.append(entity_id)
                selected_items = context.selected_context_items
            replacement_item = (notice.evidence or {}).get("replacement_context_item")
            if replacement_item is not None and isinstance(selected_items, list):
                selected_items.append(replacement_item)
                refreshed_for_entity.append(entity_id)
            else:
                unresolvable = True

        else:
            unresolvable = True

        # Transitive derived upstream_outputs invalidation:
        # Even if `entity_id` itself was replaced (e.g. auth_v1 -> auth_v2),
        # any upstream_outputs entry derived from `entity_id` is stale unless
        # independently revalidated with concrete evidence for that derived task.
        upstream_map = input_data.get("upstream_outputs")
        if isinstance(upstream_map, dict) and upstream_map:
            derived_set: set[str] = set()
            if dependency_graph is not None and hasattr(dependency_graph, "get_transitive_dependent_entities"):
                derived_set.update(dependency_graph.get_transitive_dependent_entities(entity_id))
            if notice.affected_parts:
                derived_set.update(notice.affected_parts)
            for up_tid in list(upstream_map.keys()):
                up_entity = f"task:{up_tid}"
                if up_entity == entity_id:
                    continue
                if up_entity not in derived_set:
                    continue
                found_up, rep_up = _resolve_derived_upstream_replacement(
                    up_entity, up_tid, notice, dependency_graph, context
                )
                if found_up:
                    upstream_map[up_tid] = rep_up
                    if up_entity not in refreshed_for_entity:
                        refreshed_for_entity.append(up_entity)
                else:
                    upstream_map.pop(up_tid, None)
                    if up_entity not in result.invalidated_items:
                        result.invalidated_items.append(up_entity)
                    if up_entity not in result.unresolvable_entities:
                        result.unresolvable_entities.append(up_entity)
                    unresolvable = True

        if refreshed_for_entity:
            for item in refreshed_for_entity:
                if item not in result.refreshed_items:
                    result.refreshed_items.append(item)
            if entity_id in stale_list:
                stale_list.remove(entity_id)
        if unresolvable and entity_id not in result.unresolvable_entities:
            result.unresolvable_entities.append(entity_id)

        consumed_log.append({
            "entity_id": entity_id,
            "reason": notice.reason,
            "previous_version": notice.previous_version,
            "new_version": notice.new_version,
            "refreshed_items": refreshed_for_entity,
            "unresolvable": unresolvable,
        })

    if "stale_dependencies" in metadata:
        metadata["stale_dependencies"] = stale_list

    if result.unresolvable_entities:
        result.can_safely_continue = False
        result.reason = (
            "Cannot safely continue: invalidated dependencies lack fresh replacement source: "
            + ", ".join(result.unresolvable_entities)
        )
    else:
        result.can_safely_continue = True
        result.reason = "All invalidated dependencies refreshed safely."
        # Atomically register newly adopted replacement dependency edges ONLY after safe adoption
        if adopted_edges and dependency_graph is not None:
            task_id = getattr(context, "task_id", None)
            if task_id:
                dep_entity = f"task:{task_id}"
                wf_id = getattr(context, "workflow_id", None)
                def _register_adopted() -> None:
                    worker_id = None
                    if invalidation_coordinator is not None:
                        handle = invalidation_coordinator.get_in_flight_handle(task_id)
                        if handle is not None:
                            worker_id = handle.worker_id
                    for new_src, dep_type, ref_label, old_src in adopted_edges:
                        ent_type = new_src.split(":", 1)[0]
                        dependency_graph.register_entity(
                            new_src,
                            entity_type=ent_type,
                            content=ref_label,
                        )
                        dependency_graph.record_dependency(
                            source_entity=new_src,
                            dependent_entity=dep_entity,
                            dependency_type=dep_type,
                            referenced_artifact_or_assumption=ref_label,
                            provenance=DependencyProvenanceKind.DIRECTLY_OBSERVED,
                            workflow_id=wf_id,
                            task_id=task_id,
                            worker_id=worker_id,
                            evidence={"adopted_via_replan": True, "replaced_entity": old_src},
                        )
                lock = getattr(invalidation_coordinator, "_lock", None)
                if lock is not None:
                    with lock:
                        _register_adopted()
                else:
                    _register_adopted()

    return result


class InvalidationCoordinator:
    """
    Coordinates targeted invalidations via ExecutionDependencyGraph and CanonicalEventBus.
    """

    def __init__(
        self,
        dependency_graph: ExecutionDependencyGraph,
        *,
        event_sink: Any | None = None,
    ) -> None:
        self._graph = dependency_graph
        self._event_sink = event_sink
        self._lock = threading.RLock()
        self._in_flight: dict[str, InFlightWorkHandle] = {}  # task_id -> handle
        self._task_subscribers: dict[str, list[Callable[[TargetedInvalidationNotice], None]]] = {}
        self._seen_event_ids: set[uuid.UUID] = set()
        self._last_sequence_by_entity: dict[str, int] = {}
        self._impact_history: list[ImpactAnalysisReport] = []

    def register_in_flight(
        self,
        task_id: str,
        worker_id: str,
        context: Any,
        *,
        checkpoint_callback: Callable[[], dict[str, Any]] | None = None,
        refresh_callback: Callable[[TargetedInvalidationNotice], list[str]] | None = None,
    ) -> InFlightWorkHandle:
        with self._lock:
            handle = InFlightWorkHandle(
                task_id=task_id,
                worker_id=worker_id,
                context=context,
                checkpoint_callback=checkpoint_callback,
                refresh_callback=refresh_callback,
            )
            self._in_flight[task_id] = handle
            return handle

    def unregister_in_flight(self, task_id: str) -> None:
        with self._lock:
            handle = self._in_flight.pop(task_id, None)
        if handle is not None:
            handle.cancellation_token.clear_callbacks()

    def get_cancellation_token(
        self,
        execution_id: str | None = None,
        project_id: str | None = None,
        *,
        task_id: str | None = None,
    ) -> InFlightCancellationToken | None:
        """Look up the active InFlightCancellationToken by task_id or execution_id."""
        with self._lock:
            if task_id and task_id in self._in_flight:
                return self._in_flight[task_id].cancellation_token
            if execution_id:
                for handle in self._in_flight.values():
                    ctx = handle.context
                    if ctx is not None and str(getattr(ctx, "execution_id", "") or "") == str(execution_id):
                        return handle.cancellation_token
                    if handle.task_id == str(execution_id):
                        return handle.cancellation_token
        return None

    def build_cancellation_lookup(
        self,
        base_lookup: Callable[[str | None, str | None], Any] | None = None,
    ) -> Callable[[str | None, str | None], Any]:
        """Return a lookup callable combining base_lookup with in-flight invalidation tokens."""
        def _lookup(execution_id: str | None, project_id: str | None) -> Any:
            if base_lookup is not None:
                try:
                    tok = base_lookup(execution_id, project_id)
                    if tok is not None and getattr(tok, "is_cancelled", lambda: False)():
                        return tok
                except Exception:
                    pass
            in_flight_tok = self.get_cancellation_token(execution_id, project_id)
            if in_flight_tok is not None:
                return in_flight_tok
            if base_lookup is not None:
                try:
                    return base_lookup(execution_id, project_id)
                except Exception:
                    return None
            return None

        return _lookup

    def subscribe_task(
        self,
        task_id: str,
        callback: Callable[[TargetedInvalidationNotice], None],
    ) -> None:
        with self._lock:
            self._task_subscribers.setdefault(task_id, []).append(callback)

    def get_in_flight_handle(self, task_id: str) -> InFlightWorkHandle | None:
        with self._lock:
            return self._in_flight.get(task_id)

    def consume_pending_notices(self, task_id: str) -> list[TargetedInvalidationNotice]:
        """Atomically return unconsumed notices for an in-flight task and mark them consumed."""
        with self._lock:
            handle = self._in_flight.get(task_id)
            if handle is None:
                return []
            pending = list(handle.notices[handle.consumed_count:])
            handle.consumed_count = len(handle.notices)
            return pending

    def pending_notices_count(self, task_id: str) -> int:
        with self._lock:
            handle = self._in_flight.get(task_id)
            if handle is None:
                return 0
            return max(0, len(handle.notices) - handle.consumed_count)

    @property
    def impact_history(self) -> list[ImpactAnalysisReport]:
        with self._lock:
            return list(self._impact_history)

    def _publish(self, event: Any) -> None:
        if self._event_sink is not None:
            try:
                if hasattr(self._event_sink, "publish"):
                    self._event_sink.publish(event)
            except Exception as exc:
                logger.warning("Failed to publish invalidation event: %s", exc)

    def _context_contains_entity(self, task_id: str, entity_id: str) -> bool:
        handle = self._in_flight.get(task_id)
        if handle is None or handle.context is None:
            return False
        ctx = handle.context
        if entity_id.startswith("file:"):
            fpath = entity_id.split("file:", 1)[1]
            return fpath in getattr(ctx, "file_contents", {})
        if entity_id.startswith("context:"):
            cid = entity_id.split("context:", 1)[1]
            for item in getattr(ctx, "selected_context_items", []):
                if (getattr(item, "context_id", None) or getattr(item, "item_id", None)) == cid:
                    return True
        if entity_id.startswith("task:"):
            up_id = entity_id.split("task:", 1)[1]
            return up_id in (getattr(ctx, "input_data", {}) or {}).get("upstream_outputs", {})
        return False

    def invalidate_entity(
        self,
        entity_id: str,
        *,
        reason: str,
        evidence: dict[str, Any] | None = None,
        originating_workflow_id: uuid.UUID | None = None,
        originating_task_id: str | None = None,
        new_content_hash: str | None = None,
        task_status_lookup: dict[str, str] | None = None,
    ) -> tuple[EntityInvalidated, ImpactAnalysisReport]:
        """Invalidate an entity, perform impact analysis, publish canonical event, and notify affected targets."""
        with self._lock:
            existing = self._graph.get_entity(entity_id)
            prev_ver = existing.version if existing else 1
            updated = self._graph.set_entity_status(
                entity_id,
                EntityLifecycleStatus.INVALIDATED,
                bump_version=True,
                new_content_hash=new_content_hash,
            )
            seq_ver = max(
                self._last_sequence_by_entity.get(entity_id, 0) + 1,
                updated.version,
            )
            self._last_sequence_by_entity[entity_id] = seq_ver

            status_map = dict(task_status_lookup or {})
            for tid in self._in_flight:
                status_map.setdefault(tid, "running")

            impact = self._graph.analyze_impact(
                entity_id,
                task_status_lookup=status_map,
                stale_context_checker=self._context_contains_entity,
            )
            # Mark transitively dependent derived entities as INVALIDATED so they cannot remain falsely valid
            for dep_ent_id in impact.transitive_dependents:
                if dep_ent_id != entity_id:
                    self._graph.set_entity_status(
                        dep_ent_id,
                        EntityLifecycleStatus.INVALIDATED,
                        bump_version=False,
                        metadata={"invalidated_by": entity_id, "invalidated_by_version": updated.version},
                    )
            self._impact_history.append(impact)

            event = EntityInvalidated(
                aggregate_id=originating_workflow_id or uuid.uuid4(),
                correlation_id=originating_workflow_id,
                invalidated_entity_id=entity_id,
                entity_type=updated.entity_type,
                previous_version=prev_ver,
                new_version=updated.version,
                reason=reason,
                supporting_evidence=dict(evidence or {}),
                originating_workflow_id=originating_workflow_id,
                originating_task_id=originating_task_id,
                affected_dependency_ids=impact.affected_dependency_ids,
                sequence_version=seq_ver,
            )
            self._seen_event_ids.add(event.event_id)

        self._publish(event)
        self._deliver_targeted_notifications(event, impact)
        return event, impact

    def handle_invalidation_event(
        self,
        event: EntityInvalidated,
        *,
        task_status_lookup: dict[str, str] | None = None,
    ) -> ImpactAnalysisReport | None:
        """
        Idempotent, version-checked handler for incoming EntityInvalidated events
        (e.g., from EventBus replay or out-of-order delivery).
        """
        with self._lock:
            if event.event_id in self._seen_event_ids:
                return None
            last_seq = self._last_sequence_by_entity.get(event.invalidated_entity_id, 0)
            if event.sequence_version < last_seq:
                # Out-of-order older event must NOT overwrite newer state
                return None

            self._seen_event_ids.add(event.event_id)
            self._last_sequence_by_entity[event.invalidated_entity_id] = event.sequence_version
            self._graph.set_entity_status(
                event.invalidated_entity_id,
                EntityLifecycleStatus.INVALIDATED,
                bump_version=False,
            )
            status_map = dict(task_status_lookup or {})
            for tid in self._in_flight:
                status_map.setdefault(tid, "running")
            impact = self._graph.analyze_impact(
                event.invalidated_entity_id,
                task_status_lookup=status_map,
                stale_context_checker=self._context_contains_entity,
            )
            for dep_ent_id in impact.transitive_dependents:
                if dep_ent_id != event.invalidated_entity_id:
                    self._graph.set_entity_status(
                        dep_ent_id,
                        EntityLifecycleStatus.INVALIDATED,
                        bump_version=False,
                        metadata={"invalidated_by": event.invalidated_entity_id},
                    )
            self._impact_history.append(impact)

        self._deliver_targeted_notifications(event, impact)
        return impact

    def revalidate_entity(
        self,
        entity_id: str,
        *,
        reason: str = "revalidated",
        evidence: dict[str, Any] | None = None,
        new_content_hash: str | None = None,
        upstream_entity_id: str | None = None,
        upstream_version: int | None = None,
    ) -> EntityRevalidated:
        with self._lock:
            if not isinstance(evidence, dict) or not evidence:
                raise ValueError(
                    f"Cannot revalidate '{entity_id}': non-empty evidence with provenance is required."
                )
            existing = self._graph.get_entity(entity_id)
            prev_ver = existing.version if existing else 1
            ev_dict = dict(evidence)
            resolved_up_id = (
                upstream_entity_id
                or ev_dict.get("upstream_entity_id")
                or (existing.metadata.get("invalidated_by") if existing else None)
            )
            resolved_up_ver = (
                upstream_version
                if upstream_version is not None
                else ev_dict.get("upstream_version")
                if ev_dict.get("upstream_version") is not None
                else ev_dict.get("assumption_version")
            )
            resolved_derived_id = (
                ev_dict.get("derived_entity_id")
                if "derived_entity_id" in ev_dict
                else entity_id
            )
            refreshed_val = None
            for k in ("refreshed_value", "replacement_value", "replacement_contract"):
                if k in ev_dict and ev_dict[k] is not None:
                    refreshed_val = ev_dict[k]
                    break

            ok, _ = _validate_revalidation_evidence_provenance(
                upstream_entity_id=resolved_up_id,
                upstream_version=resolved_up_ver,
                derived_entity_id=resolved_derived_id,
                expected_upstream_entity_id=resolved_up_id or "",
                expected_derived_entity_id=entity_id,
                refreshed_value=refreshed_val,
                dependency_graph=self._graph,
            )
            if not ok:
                raise ValueError(
                    f"Cannot revalidate '{entity_id}': missing, stale, or mismatched provenance "
                    f"(upstream_entity_id={resolved_up_id!r}, upstream_version={resolved_up_ver!r}, "
                    f"derived_entity_id={resolved_derived_id!r})."
                )

            reval_meta: dict[str, Any] = {
                "revalidation_evidence": ev_dict,
                "revalidation_reason": reason,
                "derived_entity_id": entity_id,
                "upstream_entity_id": resolved_up_id,
                "upstream_version": resolved_up_ver,
                "refreshed_value": refreshed_val,
                "revalidation_result": "revalidated",
            }
            updated = self._graph.set_entity_status(
                entity_id,
                EntityLifecycleStatus.REVALIDATED,
                bump_version=True,
                new_content_hash=new_content_hash,
                metadata=reval_meta,
            )
            seq_ver = max(
                self._last_sequence_by_entity.get(entity_id, 0) + 1,
                updated.version,
            )
            self._last_sequence_by_entity[entity_id] = seq_ver
            event = EntityRevalidated(
                aggregate_id=uuid.uuid4(),
                entity_id=entity_id,
                entity_type=updated.entity_type,
                previous_version=prev_ver,
                new_version=updated.version,
                reason=reason,
                supporting_evidence=dict(evidence or {}),
                sequence_version=seq_ver,
            )
            self._seen_event_ids.add(event.event_id)

        self._publish(event)
        return event

    def _deliver_targeted_notifications(
        self,
        event: EntityInvalidated,
        impact: ImpactAnalysisReport,
    ) -> None:
        """Notify ONLY affected tasks/workers; leave unaffected workers untouched."""
        for task_id in impact.affected_tasks:
            with self._lock:
                handle = self._in_flight.get(task_id)
                subs = list(self._task_subscribers.get(task_id, []))

            affected_parts = [event.invalidated_entity_id] + [
                d for d in impact.transitive_dependents if d != event.invalidated_entity_id
            ]
            action = "reconsider" if handle is not None else "continue"
            notice = TargetedInvalidationNotice(
                entity_id=event.invalidated_entity_id,
                reason=event.reason,
                previous_version=event.previous_version,
                new_version=event.new_version,
                affected_parts=affected_parts,
                evidence=dict(event.supporting_evidence),
                recommended_action=action,
            )

            if handle is not None:
                handle.notices.append(notice)
                handle.stale_entities.add(event.invalidated_entity_id)
                handle.interrupted = True
                handle.cancellation_token.cancel(
                    reason=f"invalidated:{event.invalidated_entity_id}"
                )

                # Mark stale metadata on context without wiping unrelated valid work
                ctx = handle.context
                if ctx is not None and hasattr(ctx, "metadata"):
                    stale_list = ctx.metadata.setdefault("stale_dependencies", [])
                    if event.invalidated_entity_id not in stale_list:
                        stale_list.append(event.invalidated_entity_id)

                # Checkpoint valid state before selective refresh
                if handle.checkpoint_callback is not None:
                    try:
                        ckpt = handle.checkpoint_callback()
                        for art_id in ckpt.get("preserved_artifacts", []):
                            if art_id not in handle.preserved_artifacts:
                                handle.preserved_artifacts.append(art_id)
                    except Exception:
                        pass

                # Selective context refresh
                refreshed: list[str] = []
                if handle.refresh_callback is not None:
                    try:
                        refreshed = handle.refresh_callback(notice)
                    except Exception:
                        refreshed = []

                self._publish(
                    ContextRefreshed(
                        aggregate_id=uuid.uuid4(),
                        task_id=task_id,
                        worker_id=handle.worker_id,
                        invalidated_entity_id=event.invalidated_entity_id,
                        refreshed_items=refreshed,
                        preserved_artifacts=list(handle.preserved_artifacts),
                    )
                )

            for cb in subs:
                try:
                    cb(notice)
                except Exception as exc:
                    logger.warning("Task subscriber callback failed for %s: %s", task_id, exc)

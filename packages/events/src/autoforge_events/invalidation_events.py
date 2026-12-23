"""
Canonical Invalidation, Dependency, Context Refresh, and Diagnosis Events.
"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import Field

from autoforge_events.base import BaseEvent
from autoforge_events.event_types import EventCategory, EventType


class EntityInvalidated(BaseEvent):
    """Published when an assumption, decision, artifact, or upstream result becomes invalid."""

    event_type: EventType = Field(default=EventType.ENTITY_INVALIDATED, frozen=True)
    event_category: EventCategory = Field(default=EventCategory.SYSTEM_EVENT, frozen=True)
    aggregate_type: str = Field(default="DependencyEntity", frozen=True)

    invalidated_entity_id: str = Field(..., min_length=1)
    entity_type: str = Field(default="artifact")
    previous_version: int = Field(..., ge=1)
    new_version: int | None = Field(default=None, ge=1)
    reason: str = Field(..., min_length=1)
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    originating_workflow_id: uuid.UUID | None = Field(default=None)
    originating_task_id: str | None = Field(default=None)
    affected_dependency_ids: list[str] = Field(default_factory=list)
    sequence_version: int = Field(default=1, ge=1)


class EntityRevalidated(BaseEvent):
    """Published when a previously invalidated entity is revalidated."""

    event_type: EventType = Field(default=EventType.ENTITY_REVALIDATED, frozen=True)
    event_category: EventCategory = Field(default=EventCategory.SYSTEM_EVENT, frozen=True)
    aggregate_type: str = Field(default="DependencyEntity", frozen=True)

    entity_id: str = Field(..., min_length=1)
    entity_type: str = Field(default="artifact")
    previous_version: int = Field(..., ge=1)
    new_version: int = Field(..., ge=1)
    reason: str = Field(default="revalidated")
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    sequence_version: int = Field(default=1, ge=1)


class ContextRefreshed(BaseEvent):
    """Published when an affected task/worker refreshes stale context."""

    event_type: EventType = Field(default=EventType.CONTEXT_REFRESHED, frozen=True)
    event_category: EventCategory = Field(default=EventCategory.EXECUTION, frozen=True)
    aggregate_type: str = Field(default="ExecutionContext", frozen=True)

    task_id: str = Field(..., min_length=1)
    worker_id: str | None = Field(default=None)
    invalidated_entity_id: str = Field(..., min_length=1)
    refreshed_items: list[str] = Field(default_factory=list)
    preserved_artifacts: list[str] = Field(default_factory=list)

"""Structural cancellation protocol for cross-layer cooperative cancellation.

Defines the dependency-free ``CancellationSignal`` protocol and
``CancellationLookup`` callback type so lower packages (Kernel, Execution,
Workforce, Power Engines, AI Infrastructure) can observe cancellation without
depending on ``autoforge_api`` or embedding live token objects in serializable
structures.
"""

from __future__ import annotations

from typing import Callable, Optional, Protocol, runtime_checkable


@runtime_checkable
class CancellationSignal(Protocol):
    """Minimal thread-safe cooperative cancellation handle."""

    @property
    def reason(self) -> Optional[str]:
        ...

    def is_cancelled(self) -> bool:
        ...

    def acknowledge(self) -> None:
        ...


CancellationLookup = Callable[[Optional[str], Optional[str]], Optional[CancellationSignal]]

__all__ = ["CancellationSignal", "CancellationLookup"]

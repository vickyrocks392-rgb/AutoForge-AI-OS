"""MLX Model Lifecycle and Memory Safety Manager (Fix 4).

Provides:
- Lazy loading of MLX models on demand (no eager multi-model residency).
- Safe unloading when switching models (gc.collect + mx.clear_cache).
- Active-request refcounting: never unloads a model with in-flight requests.
- Thread-safe concurrent request serialization/sharing without state corruption.
- Load time, inference time, RSS/MLX memory, and memory-failure telemetry.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import gc
import os
import subprocess
import threading
import time
from typing import Any, Callable, Iterator


def _get_process_rss_mb() -> float:
    """Return current process RSS in MiB (macOS/Linux)."""
    try:
        out = subprocess.check_output(
            ["ps", "-o", "rss=", "-p", str(os.getpid())],
            text=True,
            timeout=2.0,
        ).strip()
        if out:
            return round(int(out) / 1024.0, 2)
    except Exception:
        pass
    return 0.0


def _get_mlx_memory_mb() -> tuple[float, float]:
    """Return (active_mb, peak_mb) from mlx.core if available."""
    try:
        import mlx.core as mx
        active = mx.get_active_memory() if hasattr(mx, "get_active_memory") else mx.metal.get_active_memory()
        peak = mx.get_peak_memory() if hasattr(mx, "get_peak_memory") else mx.metal.get_peak_memory()
        return round(active / (1024.0 * 1024.0), 2), round(peak / (1024.0 * 1024.0), 2)
    except Exception:
        return 0.0, 0.0


def _clear_mlx_cache() -> None:
    """Release cached MLX Metal buffers if mlx.core is available."""
    try:
        import mlx.core as mx
        if hasattr(mx, "clear_cache"):
            mx.clear_cache()
        elif hasattr(mx, "metal") and hasattr(mx.metal, "clear_cache"):
            mx.metal.clear_cache()
    except Exception:
        pass


def _default_loader(model_id: str) -> tuple[Any, Any]:
    from mlx_lm import load
    return load(model_id)


@dataclass
class ModelLifecycleStats:
    model_id: str
    load_count: int = 0
    unload_count: int = 0
    total_load_time_ms: float = 0.0
    last_load_time_ms: float = 0.0
    inference_count: int = 0
    total_inference_time_ms: float = 0.0
    last_inference_time_ms: float = 0.0
    rss_mb_after_load: float = 0.0
    mlx_active_mb_after_load: float = 0.0
    memory_failures: int = 0


@dataclass
class ModelLifecycleEvent:
    event_type: str  # "loaded" | "unloaded" | "memory_failure" | "inference"
    model_id: str
    duration_ms: float = 0.0
    rss_mb: float = 0.0
    mlx_active_mb: float = 0.0
    mlx_peak_mb: float = 0.0
    detail: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class MLXModelLifecycleManager:
    """Thread-safe lazy-loading and memory-safe lifecycle manager for MLX models."""

    def __init__(
        self,
        *,
        max_resident_models: int = 1,
        loader: Callable[[str], tuple[Any, Any]] | None = None,
        unloader: Callable[[str, Any, Any], None] | None = None,
        cache_clearer: Callable[[], None] | None = None,
    ) -> None:
        if max_resident_models < 1:
            raise ValueError("max_resident_models must be >= 1")
        self._max_resident = max_resident_models
        self._loader = loader or _default_loader
        self._unloader = unloader
        self._cache_clearer = cache_clearer or _clear_mlx_cache

        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._loaded: dict[str, tuple[Any, Any]] = {}
        self._load_order: list[str] = []
        self._active_requests: dict[str, int] = {}
        self._stats: dict[str, ModelLifecycleStats] = {}
        self._events: list[ModelLifecycleEvent] = []

    @property
    def loaded_models(self) -> list[str]:
        with self._lock:
            return list(self._loaded.keys())

    @property
    def active_requests(self) -> dict[str, int]:
        with self._lock:
            return {k: v for k, v in self._active_requests.items() if v > 0}

    @property
    def events(self) -> list[ModelLifecycleEvent]:
        with self._lock:
            return list(self._events)

    def get_stats(self, model_id: str) -> ModelLifecycleStats:
        with self._lock:
            return self._stats.setdefault(model_id, ModelLifecycleStats(model_id=model_id))

    def all_stats(self) -> dict[str, ModelLifecycleStats]:
        with self._lock:
            return dict(self._stats)

    def _evict_if_needed_locked(self, incoming_model_id: str, wait_timeout_s: float) -> None:
        """Evict oldest idle resident model(s) until below max_resident_models."""
        deadline = time.monotonic() + wait_timeout_s
        while len(self._loaded) >= self._max_resident:
            # Find an idle resident model (never unload one with active_requests > 0)
            victim: str | None = None
            for cand in self._load_order:
                if cand != incoming_model_id and self._active_requests.get(cand, 0) == 0:
                    victim = cand
                    break
            if victim is not None:
                self._unload_locked(victim)
                continue

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Timed out waiting for active requests on {list(self._loaded.keys())} "
                    f"to drain before loading '{incoming_model_id}'"
                )
            self._cond.wait(timeout=min(remaining, 0.1))

    def _unload_locked(self, model_id: str) -> None:
        if model_id not in self._loaded:
            return
        if self._active_requests.get(model_id, 0) > 0:
            raise RuntimeError(f"Refusing to unload '{model_id}' while active requests > 0")
        model, tokenizer = self._loaded.pop(model_id)
        if model_id in self._load_order:
            self._load_order.remove(model_id)
        t0 = time.perf_counter()
        if self._unloader is not None:
            self._unloader(model_id, model, tokenizer)
        del model, tokenizer
        gc.collect()
        self._cache_clearer()
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        st = self._stats.setdefault(model_id, ModelLifecycleStats(model_id=model_id))
        st.unload_count += 1
        rss_mb = _get_process_rss_mb()
        active_mb, peak_mb = _get_mlx_memory_mb()
        self._events.append(
            ModelLifecycleEvent(
                event_type="unloaded",
                model_id=model_id,
                duration_ms=dur_ms,
                rss_mb=rss_mb,
                mlx_active_mb=active_mb,
                mlx_peak_mb=peak_mb,
            )
        )

    def acquire_model(
        self,
        model_id: str,
        *,
        wait_timeout_s: float = 120.0,
    ) -> tuple[Any, Any]:
        """Lazy-load (or reuse) model_id and increment its active request count."""
        with self._lock:
            if model_id in self._loaded:
                self._active_requests[model_id] = self._active_requests.get(model_id, 0) + 1
                if model_id in self._load_order:
                    self._load_order.remove(model_id)
                self._load_order.append(model_id)
                return self._loaded[model_id]

            self._evict_if_needed_locked(model_id, wait_timeout_s)

            st = self._stats.setdefault(model_id, ModelLifecycleStats(model_id=model_id))
            t0 = time.perf_counter()
            try:
                model, tokenizer = self._loader(model_id)
            except (MemoryError, RuntimeError) as exc:
                msg = str(exc).lower()
                if isinstance(exc, MemoryError) or any(k in msg for k in ("memory", "oom", "metal", "alloc")):
                    st.memory_failures += 1
                    rss_mb = _get_process_rss_mb()
                    active_mb, peak_mb = _get_mlx_memory_mb()
                    self._events.append(
                        ModelLifecycleEvent(
                            event_type="memory_failure",
                            model_id=model_id,
                            rss_mb=rss_mb,
                            mlx_active_mb=active_mb,
                            mlx_peak_mb=peak_mb,
                            detail=str(exc)[:300],
                        )
                    )
                raise
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            rss_mb = _get_process_rss_mb()
            active_mb, peak_mb = _get_mlx_memory_mb()

            self._loaded[model_id] = (model, tokenizer)
            self._load_order.append(model_id)
            self._active_requests[model_id] = self._active_requests.get(model_id, 0) + 1

            st.load_count += 1
            st.last_load_time_ms = dur_ms
            st.total_load_time_ms = round(st.total_load_time_ms + dur_ms, 2)
            st.rss_mb_after_load = rss_mb
            st.mlx_active_mb_after_load = active_mb

            self._events.append(
                ModelLifecycleEvent(
                    event_type="loaded",
                    model_id=model_id,
                    duration_ms=dur_ms,
                    rss_mb=rss_mb,
                    mlx_active_mb=active_mb,
                    mlx_peak_mb=peak_mb,
                )
            )
            return model, tokenizer

    def release_model(self, model_id: str, *, inference_time_ms: float | None = None) -> None:
        """Decrement active request count and wake any waiters."""
        with self._lock:
            cur = self._active_requests.get(model_id, 0)
            if cur > 0:
                self._active_requests[model_id] = cur - 1
            if inference_time_ms is not None:
                st = self._stats.setdefault(model_id, ModelLifecycleStats(model_id=model_id))
                st.inference_count += 1
                st.last_inference_time_ms = round(inference_time_ms, 2)
                st.total_inference_time_ms = round(st.total_inference_time_ms + inference_time_ms, 2)
                rss_mb = _get_process_rss_mb()
                active_mb, peak_mb = _get_mlx_memory_mb()
                self._events.append(
                    ModelLifecycleEvent(
                        event_type="inference",
                        model_id=model_id,
                        duration_ms=round(inference_time_ms, 2),
                        rss_mb=rss_mb,
                        mlx_active_mb=active_mb,
                        mlx_peak_mb=peak_mb,
                    )
                )
            self._cond.notify_all()

    @contextmanager
    def use_model(self, model_id: str, *, wait_timeout_s: float = 120.0) -> Iterator[tuple[Any, Any]]:
        """Context manager that safely acquires, times, and releases a model."""
        pair = self.acquire_model(model_id, wait_timeout_s=wait_timeout_s)
        t0 = time.perf_counter()
        try:
            yield pair
        finally:
            dur_ms = (time.perf_counter() - t0) * 1000.0
            self.release_model(model_id, inference_time_ms=dur_ms)

    def unload_idle(self, model_id: str) -> bool:
        """Unload model_id if it has no active requests; returns True if unloaded."""
        with self._lock:
            if model_id not in self._loaded:
                return False
            if self._active_requests.get(model_id, 0) > 0:
                return False
            self._unload_locked(model_id)
            return True

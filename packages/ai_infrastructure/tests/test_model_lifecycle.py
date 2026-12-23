"""Targeted tests for MLX Model Lifecycle and Memory Safety (Fix 4)."""

from __future__ import annotations

import threading
import time

import pytest

from autoforge_ai_infrastructure.model_lifecycle import MLXModelLifecycleManager


class TestMLXModelLifecycleManager:
    def test_lazy_load_and_single_resident_unload(self):
        loaded_log: list[str] = []
        unloaded_log: list[str] = []
        cache_clears: list[int] = []

        def _loader(mid: str):
            loaded_log.append(mid)
            return ({"model": mid}, {"tok": mid})

        def _unloader(mid: str, m, t):
            unloaded_log.append(mid)

        mgr = MLXModelLifecycleManager(
            max_resident_models=1,
            loader=_loader,
            unloader=_unloader,
            cache_clearer=lambda: cache_clears.append(1),
        )
        assert mgr.loaded_models == []

        with mgr.use_model("model-a") as (m, _):
            assert m["model"] == "model-a"
            assert mgr.loaded_models == ["model-a"]
            assert mgr.active_requests == {"model-a": 1}

        assert mgr.active_requests == {}

        # Switching to model-b unloads model-a safely
        with mgr.use_model("model-b") as (m, _):
            assert m["model"] == "model-b"
            assert mgr.loaded_models == ["model-b"]

        assert loaded_log == ["model-a", "model-b"]
        assert unloaded_log == ["model-a"]
        assert len(cache_clears) == 1
        assert mgr.get_stats("model-a").unload_count == 1
        assert mgr.get_stats("model-a").inference_count == 1

    def test_does_not_unload_model_with_active_requests(self):
        unloaded_while_active: list[bool] = []
        mgr = MLXModelLifecycleManager(
            max_resident_models=1,
            loader=lambda mid: ({"model": mid}, None),
            cache_clearer=lambda: None,
        )

        entered_a = threading.Event()
        release_a = threading.Event()
        b_acquired = threading.Event()

        def _worker_a():
            with mgr.use_model("model-a"):
                entered_a.set()
                release_a.wait(timeout=2.0)

        def _worker_b():
            entered_a.wait(timeout=2.0)
            with mgr.use_model("model-b"):
                # By the time model-b is acquired, model-a MUST have 0 active requests
                unloaded_while_active.append(mgr.active_requests.get("model-a", 0) > 0)
                b_acquired.set()

        ta = threading.Thread(target=_worker_a)
        tb = threading.Thread(target=_worker_b)
        ta.start()
        tb.start()

        entered_a.wait(timeout=2.0)
        time.sleep(0.05)
        # While A is active, B must be waiting and A must still be resident
        assert not b_acquired.is_set()
        assert mgr.unload_idle("model-a") is False
        assert "model-a" in mgr.loaded_models

        release_a.set()
        ta.join(timeout=2.0)
        tb.join(timeout=2.0)

        assert b_acquired.is_set()
        assert unloaded_while_active == [False]

    def test_memory_failure_recorded(self):
        def _oom_loader(mid: str):
            raise MemoryError("Simulated Metal OOM")

        mgr = MLXModelLifecycleManager(
            max_resident_models=1,
            loader=_oom_loader,
            cache_clearer=lambda: None,
        )
        with pytest.raises(MemoryError):
            mgr.acquire_model("huge-model")

        stats = mgr.get_stats("huge-model")
        assert stats.memory_failures == 1
        assert any(e.event_type == "memory_failure" for e in mgr.events)

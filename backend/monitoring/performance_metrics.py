"""Bounded, low-cardinality performance instrumentation.

This module is observability only. It does not change monitoring
behavior, detection semantics, queue semantics, or persistence.
"""

import threading
import time
from collections import deque
from typing import Any


_DEFAULT_MAX_SAMPLES = 1000


class FramePerformanceMetrics:
    """Thread-safe bounded metrics for frame processing stages."""

    def __init__(self, max_samples=_DEFAULT_MAX_SAMPLES):
        self._max_samples = max(1, int(max_samples))
        self._lock = threading.Lock()
        self._durations: dict[str, deque] = {}
        self._counts: dict[str, int] = {}
        self._gauges: dict[str, float] = {}

    def _duration_store(self, name):
        store = self._durations.get(name)
        if store is None:
            store = deque(maxlen=self._max_samples)
            self._durations[name] = store
        return store

    def record_duration(self, name, seconds):
        value = float(seconds)
        if value < 0:
            value = 0.0
        with self._lock:
            self._duration_store(name).append(value)

    def record_batch_size(self, size):
        with self._lock:
            self._duration_store("batch_size").append(float(size))

    def record_queue_depth(self, depth):
        self.set_gauge("event_queue_depth", float(depth))

    def increment(self, name, amount=1):
        with self._lock:
            self._counts[name] = self._counts.get(name, 0) + int(amount)

    def set_gauge(self, name, value):
        with self._lock:
            self._gauges[name] = float(value)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            durations = {}
            for name, samples in self._durations.items():
                values = list(samples)
                durations[name] = {
                    "count": len(values),
                    "min_seconds": min(values) if values else 0.0,
                    "max_seconds": max(values) if values else 0.0,
                    "mean_seconds": (
                        sum(values) / len(values) if values else 0.0
                    ),
                }
            return {
                "counts": dict(self._counts),
                "gauges": dict(self._gauges),
                "durations": durations,
                "max_samples": self._max_samples,
            }

    def reset(self):
        with self._lock:
            self._durations.clear()
            self._counts.clear()
            self._gauges.clear()


frame_metrics = FramePerformanceMetrics()


def monotonic_now():
    return time.perf_counter()


def record_stage(name, started_at):
    frame_metrics.record_duration(name, time.perf_counter() - started_at)


def timed_stage(name):
    """Context manager for a timed stage."""

    class _Timer:
        def __enter__(self):
            self.started = time.perf_counter()
            return self

        def __exit__(self, *_):
            frame_metrics.record_duration(name, time.perf_counter() - self.started)

    return _Timer()
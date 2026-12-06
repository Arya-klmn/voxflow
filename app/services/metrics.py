"""In-memory latency metrics. Only real measurements are recorded; nothing is pre-filled."""
import math
import threading
import time
from collections import defaultdict, deque

SERIES = {
    "network_rtt_ms": "WebSocket round trip (browser ↔ server)",
    "frame_processing_ms": "Server audio-frame processing (VAD)",
    "first_partial_ms": "Speech onset → first partial text",
    "partial_interval_ms": "Interval between partial updates",
    "partial_decode_ms": "Partial decode time",
    "final_latency_ms": "Utterance end → final text",
    "final_decode_ms": "Final decode time",
    "translation_ms": "Translation time",
    "segment_total_ms": "Speech onset → final text",
}


class MetricsRegistry:
    def __init__(self, window: int = 500) -> None:
        self._data: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=window))
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.sessions = 0

    def record(self, name: str, value_ms: float) -> None:
        with self._lock:
            self._data[name].append(float(value_ms))

    def session_started(self) -> None:
        with self._lock:
            self.sessions += 1

    @staticmethod
    def _pct(sorted_vals: list[float], q: float) -> float:
        idx = max(0, min(len(sorted_vals) - 1, math.ceil(q * len(sorted_vals)) - 1))
        return sorted_vals[idx]

    def summary(self) -> dict:
        with self._lock:
            snapshot = {k: list(v) for k, v in self._data.items()}
            sessions = self.sessions
        out = {}
        for key, label in SERIES.items():
            vals = sorted(snapshot.get(key, []))
            if not vals:
                out[key] = {"label": label, "count": 0}
                continue
            out[key] = {
                "label": label,
                "count": len(vals),
                "mean": round(sum(vals) / len(vals), 1),
                "p50": round(self._pct(vals, 0.5), 1),
                "p95": round(self._pct(vals, 0.95), 1),
                "last": round(snapshot[key][-1], 1),
            }
        return {"sessions": sessions, "uptime_s": round(time.time() - self.started_at), "series": out}


def account_metrics(app, account_id):
    """Process-local latency telemetry, isolated by account and bounded in memory."""
    registry = app.state.account_metrics
    # HTTP and WebSocket calls can come from separate threads.
    with app.state.metrics._lock:
        if account_id not in registry:
            if len(registry) >= 500: registry.pop(next(iter(registry)))
            registry[account_id] = MetricsRegistry()
        return registry[account_id]

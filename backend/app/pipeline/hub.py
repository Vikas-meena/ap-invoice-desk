"""In-process event log per run. The SSE endpoint replays it, then follows it.

Only the newest runs are kept; older ones are rebuilt from the database when asked for."""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Callable

from ..db import now_iso

KEEP_RUNS = 200


class Hub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[int, list[dict]] = defaultdict(list)
        self._listeners: list[Callable[[int, dict], None]] = []

    def publish(self, run_id: int, name: str, data: dict) -> dict:
        with self._lock:
            event = {"seq": len(self._events[run_id]) + 1, "event": name, "run_id": run_id, "ts": now_iso(),
                     "data": {"run_id": run_id, **data}}
            self._events[run_id].append(event)
            while len(self._events) > KEEP_RUNS:
                del self._events[min(self._events)]
            listeners = list(self._listeners)
        for fn in listeners:
            fn(run_id, event)
        return event

    def events(self, run_id: int, after: int = 0) -> list[dict]:
        with self._lock:
            return [e for e in self._events.get(run_id, []) if e["seq"] > after]

    def subscribe(self, fn: Callable[[int, dict], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def unsubscribe(self, fn: Callable[[int, dict], None]) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


hub = Hub()

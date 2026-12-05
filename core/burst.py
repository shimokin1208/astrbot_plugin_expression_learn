"""Hold back-to-back messages until the sender goes quiet."""

from __future__ import annotations

import threading


class BurstBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._items: dict[str, dict] = {}

    def push(self, key: str, text: str, *, now: float, max_seconds: float) -> tuple[int, str | None]:
        """Append one fragment.

        Returns (token, merged). merged is set when this fragment already hit the
        max wait and should go out immediately. Otherwise the caller waits, then
        calls finish with the same token.
        """
        piece = (text or "").strip()
        if not key or not piece:
            return 0, None
        with self._lock:
            burst = self._items.get(key)
            if burst is not None and now - float(burst["started"]) >= max_seconds:
                parts = list(burst["parts"]) + [piece]
                self._items.pop(key, None)
                self._seq += 1
                return self._seq, "\n".join(parts)
            if burst is None:
                burst = {"started": now, "token": 0, "parts": []}
                self._items[key] = burst
            burst["parts"].append(piece)
            self._seq += 1
            burst["token"] = self._seq
            return self._seq, None

    def finish(self, key: str, token: int) -> str | None:
        """Return the joined text if this waiter is still the newest one."""
        with self._lock:
            burst = self._items.get(key)
            if burst is None or burst.get("token") != token:
                return None
            self._items.pop(key, None)
            return "\n".join(part for part in burst["parts"] if part)

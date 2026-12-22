"""Limite de requisições simples em memória (janela deslizante), por chave (IP ou usuário).

Suficiente para uma única instância da API (MVP, SPEC §18). Em várias instâncias, trocar por
Redis.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from app.core.errors import AppError


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float = 60.0) -> None:
        self.limit, self.window = limit, window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry = int(self.window - (now - hits[0])) + 1
                raise AppError(
                    429,
                    "rate_limited",
                    "muitas tentativas; aguarde e tente novamente",
                    {"retry_after_seconds": retry},
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

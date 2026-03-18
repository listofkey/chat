from __future__ import annotations

import json
from uuid import UUID

import redis

from app.core.config import get_settings

settings = get_settings()


class SessionCache:
    def __init__(self) -> None:
        self._client = None
        if settings.redis_url:
            try:
                self._client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
            except Exception:
                self._client = None

    def _key(self, session_id: UUID) -> str:
        return f"jianchat:session:{session_id}:context"

    def get_recent_messages(self, session_id: UUID) -> dict | None:
        if not self._client:
            return None
        try:
            raw = self._client.get(self._key(session_id))
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def set_recent_messages(self, session_id: UUID, payload: dict) -> None:
        if not self._client:
            return
        try:
            self._client.setex(self._key(session_id), settings.session_cache_ttl_seconds, json.dumps(payload))
        except Exception:
            return

    def invalidate(self, session_id: UUID) -> None:
        if not self._client:
            return
        try:
            self._client.delete(self._key(session_id))
        except Exception:
            return


session_cache = SessionCache()

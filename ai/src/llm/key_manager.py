"""Thread-safe + Redis-shared API key rotation, Retry-After cooldowns, and exhaustion tracking."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

_DEFAULT_RATE_LIMIT_COOLDOWN_S = 60
_DEFAULT_PERMANENT_FAIL_TTL_S = 86_400


def _fingerprint_key(api_key: str) -> str:
    """One-way SHA-256 hash so raw API keys are never persisted in memory or Redis."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]


class KeyManager:
    """Shared (Redis-backed when configured, in-memory fallback) key rotation and health tracker."""

    def __init__(self, *, redis_url: Optional[str] = None, namespace: str = "jobora:llm") -> None:
        self._lock = threading.Lock()
        self._exhausted_until: dict[str, dict[str, float]] = {}
        self._cooldown_until: dict[str, dict[str, float]] = {}
        self._cursors: dict[str, int] = {}
        self._namespace = namespace
        self._redis_url = redis_url if redis_url is not None else os.getenv("REDIS_URL", "").strip()
        self._redis_client = None
        self._redis_init_attempted = False

    def _get_redis(self):
        if self._redis_client is not None:
            return self._redis_client
        if self._redis_init_attempted or not self._redis_url:
            return None
        with self._lock:
            if self._redis_init_attempted:
                return self._redis_client
            self._redis_init_attempted = True
            try:
                import redis

                kwargs: dict = {
                    "decode_responses": True,
                    "socket_timeout": 2,
                    "socket_connect_timeout": 2,
                }
                if self._redis_url.startswith("rediss://"):
                    cert_reqs = os.getenv("REDIS_SSL_CERT_REQS", "required").strip().lower()
                    kwargs["ssl_cert_reqs"] = None if cert_reqs == "none" else cert_reqs
                client = redis.Redis.from_url(self._redis_url, **kwargs)
                self._redis_client = client
            except Exception as err:
                logger.debug("KeyManager using in-memory state (Redis unavailable): %s", err)
                self._redis_client = None
            return self._redis_client

    def _blocked_fingerprints(self, provider_name: str, api_keys: list[str]) -> set[str]:
        now = time.monotonic()
        blocked: set[str] = set()
        with self._lock:
            for store in (self._exhausted_until, self._cooldown_until):
                pmap = store.get(provider_name)
                if not pmap:
                    continue
                expired = [fp for fp, until in pmap.items() if until <= now]
                for fp in expired:
                    pmap.pop(fp, None)
                blocked.update(pmap.keys())

        rc = self._get_redis()
        if rc is not None and api_keys:
            try:
                fps = [_fingerprint_key(k) for k in api_keys]
                keys_to_check = []
                for fp in fps:
                    keys_to_check.append(f"{self._namespace}:exhausted:{provider_name}:{fp}")
                    keys_to_check.append(f"{self._namespace}:cooldown:{provider_name}:{fp}")
                vals = rc.mget(keys_to_check)
                for idx, fp in enumerate(fps):
                    if vals[idx * 2] or vals[idx * 2 + 1]:
                        blocked.add(fp)
            except Exception:
                pass
        return blocked

    def get_active_keys(self, provider_name: str, api_keys: list[str]) -> list[tuple[int, str]]:
        """Return active (1-based key_index, api_key) pairs skipping cooled-down or exhausted keys."""
        total_keys = len(api_keys)
        if total_keys <= 0:
            return []

        start: Optional[int] = None
        rc = self._get_redis()
        if rc is not None:
            try:
                start = int(rc.incr(f"{self._namespace}:cursor:{provider_name}")) % total_keys
            except Exception:
                start = None

        blocked = self._blocked_fingerprints(provider_name, api_keys)
        with self._lock:
            if start is None:
                start = self._cursors.get(provider_name, 0) % total_keys
            ordered = [(start + offset) % total_keys for offset in range(total_keys)]
            active = [
                (idx + 1, api_keys[idx])
                for idx in ordered
                if _fingerprint_key(api_keys[idx]) not in blocked
            ]
            if active:
                first_zero_idx = active[0][0] - 1
                self._cursors[provider_name] = (first_zero_idx + 1) % total_keys
            return active

    def record_outcome(
        self,
        provider_name: str,
        key_index: int,
        api_key: str,
        total_keys: int,
        permanent_fail: bool = False,
        cooldown_seconds: Optional[float] = None,
    ) -> None:
        """Record success/failure outcome and propagate Retry-After cooldowns across workers."""
        fp = _fingerprint_key(api_key) if api_key else ""
        now = time.monotonic()

        with self._lock:
            if fp and permanent_fail:
                self._exhausted_until.setdefault(provider_name, {})[fp] = now + _DEFAULT_PERMANENT_FAIL_TTL_S
            elif fp and cooldown_seconds is not None and cooldown_seconds > 0:
                self._cooldown_until.setdefault(provider_name, {})[fp] = now + float(cooldown_seconds)
            if total_keys > 0:
                self._cursors[provider_name] = key_index % total_keys

        rc = self._get_redis()
        if rc is not None and fp:
            try:
                if permanent_fail:
                    rc.set(
                        f"{self._namespace}:exhausted:{provider_name}:{fp}",
                        "1",
                        ex=_DEFAULT_PERMANENT_FAIL_TTL_S,
                    )
                elif cooldown_seconds is not None and cooldown_seconds > 0:
                    ttl = max(1, int(round(cooldown_seconds)))
                    rc.set(
                        f"{self._namespace}:cooldown:{provider_name}:{fp}",
                        "1",
                        ex=ttl,
                    )
            except Exception:
                pass

    def default_rate_limit_cooldown(self, retry_after_seconds: Optional[float]) -> float:
        if retry_after_seconds is not None and retry_after_seconds > 0:
            return min(600.0, float(retry_after_seconds))
        return float(_DEFAULT_RATE_LIMIT_COOLDOWN_S)

    def reset(self, provider_name: Optional[str] = None) -> None:
        """Clear local rotation cursors and blocked-key state."""
        with self._lock:
            if provider_name is None:
                self._exhausted_until.clear()
                self._cooldown_until.clear()
                self._cursors.clear()
            else:
                self._exhausted_until.pop(provider_name, None)
                self._cooldown_until.pop(provider_name, None)
                self._cursors.pop(provider_name, None)

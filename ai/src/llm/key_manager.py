import hashlib
import threading
from typing import Optional


def _fingerprint_key(api_key: str) -> str:
    """Returns a short one-way SHA-256 hash so raw API keys are never retained in state."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]


class KeyManager:
    """Thread-safe round-robin API key rotation and permanent failure tracker per provider."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._exhausted_fingerprints: dict[str, set[str]] = {}
        self._cursors: dict[str, int] = {}

    def get_active_keys(self, provider_name: str, api_keys: list[str]) -> list[tuple[int, str]]:
        """
        Returns active (1-based key_index, api_key) pairs in round-robin order,
        skipping keys previously marked permanently exhausted, and advances the cursor.
        """
        total_keys = len(api_keys)
        if total_keys <= 0:
            return []

        with self._lock:
            start = self._cursors.get(provider_name, 0) % total_keys
            exhausted = self._exhausted_fingerprints.setdefault(provider_name, set())
            ordered = [(start + offset) % total_keys for offset in range(total_keys)]
            active = [
                (idx + 1, api_keys[idx])
                for idx in ordered
                if _fingerprint_key(api_keys[idx]) not in exhausted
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
    ) -> None:
        """Records the outcome for a key attempt and rotates the provider cursor."""
        with self._lock:
            if permanent_fail and api_key:
                self._exhausted_fingerprints.setdefault(provider_name, set()).add(_fingerprint_key(api_key))
            if total_keys > 0:
                self._cursors[provider_name] = key_index % total_keys

    def reset(self, provider_name: Optional[str] = None) -> None:
        """Clears rotation cursors and exhausted-key state (all providers or one)."""
        with self._lock:
            if provider_name is None:
                self._exhausted_fingerprints.clear()
                self._cursors.clear()
            else:
                self._exhausted_fingerprints.pop(provider_name, None)
                self._cursors.pop(provider_name, None)

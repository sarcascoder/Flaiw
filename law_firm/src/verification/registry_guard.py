"""
Registry verification guard that ensures no client document data is sent
to external services. Only cache lookups and offline datasets are used.

Design:
- Each state has a cache_dir populated by offline sync jobs (performed by legal teams).
- Verification functions accept hashed keys or normalized identifiers, not raw PII.
- Any network access must be explicitly enabled and will be blocked by privacy guard.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Dict, Any
import hashlib


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class RegistryCache:
    def __init__(self, cache_dir: str):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # Nest directories by prefix for filesystem scalability
        return self.cache_dir / key[:2] / key[2:4] / f"{key}.json"

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        p = self._path(key)
        if p.exists():
            try:
                return json.loads(p.read_text())
            except Exception:
                return None
        return None

    def put(self, key: str, value: Dict[str, Any]) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, ensure_ascii=False, indent=2))


class VerificationService:
    """Offline-only verification service using hashed keys and local caches."""

    def __init__(self, registries_cfg: Dict[str, Any]):
        self.state_caches: Dict[str, RegistryCache] = {}
        for state, cfg in registries_cfg.items():
            cache_dir = cfg.get("cache_dir") or f"data/evidence_cache/{state}"
            self.state_caches[state] = RegistryCache(cache_dir)

    def verify_sale_deed(self, state: str, doc_number: str, reg_date: str) -> Dict[str, Any]:
        """Verify sale deed using hashed key lookup in cache only."""
        cache = self.state_caches.get(state)
        if not cache:
            return {"verified": False, "reason": "state_not_supported"}
        key = sha256(f"sale_deed|{state}|{doc_number}|{reg_date}")
        data = cache.get(key)
        if data is None:
            return {"verified": False, "reason": "not_in_cache"}
        return {"verified": True, "evidence": data}

    def verify_rtc(self, state: str, survey_number: str, village: str) -> Dict[str, Any]:
        cache = self.state_caches.get(state)
        if not cache:
            return {"verified": False, "reason": "state_not_supported"}
        key = sha256(f"rtc|{state}|{survey_number}|{village}")
        data = cache.get(key)
        if data is None:
            return {"verified": False, "reason": "not_in_cache"}
        return {"verified": True, "evidence": data}

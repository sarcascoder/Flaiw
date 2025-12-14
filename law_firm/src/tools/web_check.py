"""
Safe web check utility that fetches public pages from allowed domains only.
It never sends document data; only performs GET requests and returns limited text.
"""
from __future__ import annotations

import os
from typing import Optional, Tuple

from security.privacy_guard import apply_requests_blocking, block_outbound_network


def _allowed_domains_from_env() -> list[str]:
    raw = os.getenv("ALLOWED_DOMAINS", "localhost,127.0.0.1")
    return [d.strip() for d in raw.split(",") if d.strip()]


def fetch_url(url: str, timeout: int = 10, max_chars: int = 20000) -> Tuple[bool, str]:
    """Fetch a URL if its host is in ALLOWED_DOMAINS. Returns (ok, text_or_error)."""
    try:
        import requests  # type: ignore
    except Exception as e:
        return False, f"requests not available: {e}"

    allowed = _allowed_domains_from_env()
    if not allowed:
        return False, "No allowed domains configured. Set ALLOWED_DOMAINS env var."

    # Apply requests blocking and socket allowlist
    apply_requests_blocking()
    try:
        with block_outbound_network(allowed_domains=allowed):
            resp = requests.get(url, timeout=timeout)
            ct = resp.headers.get("content-type", "")
            if "text" not in ct and "json" not in ct:
                return False, f"Unsupported content-type: {ct}"
            text = resp.text
            if len(text) > max_chars:
                text = text[:max_chars]
            return True, text
    except Exception as e:
        return False, f"Fetch blocked or failed: {e}"

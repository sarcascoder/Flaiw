"""
Privacy guard to enforce local-only processing and prevent data egress.

Features:
- Outbound network guard (optionally blocks requests calls)
- Redaction helpers to avoid logging PII or full text
- Decorators to mark functions as no-network
"""
from __future__ import annotations

import os
import functools
import socket
from contextlib import contextmanager
from typing import Any, Callable, Iterable


class OutboundNetworkBlocked(Exception):
    pass


def is_allowed_host(host: str, allowed_domains: Iterable[str]) -> bool:
    host = host.lower()
    for domain in allowed_domains:
        if host == domain or host.endswith("." + domain):
            return True
    return False


@contextmanager
def block_outbound_network(allowed_domains: Iterable[str]):
    """Monkey-patch socket to block outbound connections except allowed domains."""
    real_create_conn = socket.create_connection

    def guarded_create_connection(address, *args, **kwargs):
        host, port = address
        if not is_allowed_host(host, allowed_domains):
            raise OutboundNetworkBlocked(
                f"Outbound network blocked to host: {host}:{port}"
            )
        return real_create_conn(address, *args, **kwargs)

    try:
        socket.create_connection = guarded_create_connection  # type: ignore
        yield
    finally:
        socket.create_connection = real_create_conn  # type: ignore


def redact_text(text: str, max_len: int = 256) -> str:
    if text is None:
        return ""
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[: max_len // 2] + " … " + text[-max_len // 2 :]


def no_network(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to enforce no outbound network for the wrapped function."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        allowed = os.getenv("ALLOWED_DOMAINS", "localhost,127.0.0.1").split(",")
        with block_outbound_network(allowed_domains=[d.strip() for d in allowed if d.strip()]):
            return func(*args, **kwargs)

    return wrapper


def configure_offline_transformers():
    """Configure Hugging Face/transformers for fully offline usage."""
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    # Disable telemetry
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def apply_requests_blocking():
    """Patch requests to prevent outbound calls unless explicitly allowed."""
    try:
        import requests  # type: ignore
        from urllib.parse import urlparse

        real_request = requests.sessions.Session.request

        def guarded_request(self, method, url, *args, **kwargs):
            parsed = urlparse(url)
            host = parsed.hostname or ""
            allowed = os.getenv("ALLOWED_DOMAINS", "localhost,127.0.0.1").split(",")
            if not is_allowed_host(host, [d.strip() for d in allowed if d.strip()]):
                raise OutboundNetworkBlocked(f"Requests blocked to: {url}")
            return real_request(self, method, url, *args, **kwargs)

        requests.sessions.Session.request = guarded_request  # type: ignore
    except Exception:
        # If requests not installed or patching fails, skip silently
        pass

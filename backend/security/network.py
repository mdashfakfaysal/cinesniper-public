"""Strict outbound network allowlist to prevent SSRF and credential exfiltration."""
from __future__ import annotations

from urllib.parse import urlparse

ALLOWED_OUTBOUND_HOSTS: frozenset[str] = frozenset(
    {
        "starcineplex.com",
        "www.starcineplex.com",
        "id.starcineplex.com",
        "api.kichole.com",
        "api.telegram.org",
    }
)


class OutboundPolicyError(PermissionError):
    """Raised when code attempts an outbound request to a non-allowlisted host."""


def assert_allowed_outbound_url(url: str, extra_allowed: set[str] | None = None) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise OutboundPolicyError(f"Only HTTPS outbound requests are permitted (got scheme={parsed.scheme!r})")
    host = (parsed.hostname or "").lower()
    allowed = ALLOWED_OUTBOUND_HOSTS | (extra_allowed or set())
    if host not in allowed:
        raise OutboundPolicyError(f"Outbound host {host!r} is not in CineSniper's strict allowlist")
    return url

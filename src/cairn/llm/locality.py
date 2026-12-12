from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


def classify_host(base_url: str) -> str:
    """Return "loopback", "rfc1918", or "public" for the host in base_url.

    A hostname that fails to resolve is treated as "public" (fail closed —
    the caller must then explicitly override to proceed), per
    docs/provider_policy.md's locality-validation rule.
    """
    host = urlparse(base_url).hostname
    if not host:
        return "public"
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        try:
            resolved = socket.gethostbyname(host)
            addr = ipaddress.ip_address(resolved)
        except (OSError, ValueError):
            return "public"
    if addr.is_loopback:
        return "loopback"
    if addr.is_private:
        return "rfc1918"
    return "public"

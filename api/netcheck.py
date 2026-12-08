"""Which model endpoints the server may call.

A connection's endpoint is chosen by a client, and the server sends requests
there, so on a shared server it must not reach the server's own network:
  - always refused: loopback (localhost), link-local (including the cloud
    metadata address 169.254.169.254), multicast, unspecified and reserved
    addresses;
  - refused unless ALLOW_PRIVATE_ENDPOINTS=true: private networks (10/8,
    172.16/12, 192.168/16, 100.64/10, fc00::/7). A self-hosted server whose
    models are on its own network turns this on.

The host name is resolved and every address it gives is checked, when a
connection is saved, when it is tested and before each run. A name that does
not resolve is let through: the request then fails and is recorded as failed.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from api import mailer


class EndpointBlocked(ValueError):
    pass


def _resolve(host: str) -> list[str]:
    """Every address a name resolves to; [] if it does not resolve. Tests replace this."""
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except (socket.gaierror, UnicodeError):
        return []


def private_allowed() -> bool:
    return mailer._setting("ALLOW_PRIVATE_ENDPOINTS").lower() in ("1", "true", "yes")


def _why_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "the server itself (loopback)"
    if ip.is_link_local:
        return "a link-local address (such as the cloud metadata service)"
    if ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return "a reserved address"
    if ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10"):
        return None if private_allowed() else "a private network (set ALLOW_PRIVATE_ENDPOINTS=true to allow)"
    return None


def check_endpoint(url: str) -> None:
    """Raise EndpointBlocked if the server must not call this endpoint."""
    host = urlsplit(url).hostname
    if not host:
        raise EndpointBlocked("The endpoint has no host name")
    try:
        addresses = [host] if ipaddress.ip_address(host) else []
    except ValueError:
        if host.lower() == "localhost" or host.lower().endswith(".localhost"):
            raise EndpointBlocked("The endpoint points at the server itself (localhost)") from None
        addresses = _resolve(host)
    for addr in addresses:
        why = _why_blocked(ipaddress.ip_address(addr.split("%")[0]))
        if why:
            raise EndpointBlocked(f"The endpoint {host} points at {why}")

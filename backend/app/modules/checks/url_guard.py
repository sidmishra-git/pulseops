"""Protection against SSRF (server-side request forgery).

PulseOps makes HTTP requests to addresses that users type. Without checks, a user could
enter http://169.254.169.254/ (cloud credentials) or http://localhost:6379/ (our Redis)
and use OUR server to reach things only our server can see.

Rules: http/https only, a few normal web ports, no user:password@ in the URL, and every
IP address the name resolves to must be a public one. The caller then connects to the
exact IP that was checked (see http_check.py), so DNS cannot change in between.
"""

import asyncio
import contextlib
import ipaddress
import socket
from dataclasses import dataclass

import httpx

from app.config import get_settings

ALLOWED_SCHEMES = ("http", "https")
ALLOWED_PORTS = (80, 443, 8080, 8443)

# Ranges that look public to Python but must not be reachable from here.
EXTRA_BLOCKED_NETWORKS = (
    ipaddress.ip_network("168.63.129.16/32"),  # Azure's internal platform address
    ipaddress.ip_network("64:ff9b::/96"),  # IPv6 form of IPv4 addresses (NAT64)
)


class BlockedDestination(Exception):
    """The URL is not allowed."""


class DnsError(Exception):
    """The host name could not be resolved."""


@dataclass(frozen=True)
class Target:
    url: httpx.URL
    host: str  # ascii host name, or an IP address
    port: int


def parse_url(raw: str) -> Target:
    """Check the parts of a URL that can be judged without any network traffic.

    We parse with httpx, the same library that sends the request, so the checker and
    the sender can never disagree about which host a URL means.
    """
    try:
        url = httpx.URL(raw)
        host = url.raw_host.decode("ascii").lower()
        port = url.port or (443 if url.scheme == "https" else 80)
    except (httpx.InvalidURL, UnicodeError, ValueError) as exc:
        raise BlockedDestination("That is not a valid URL") from exc

    if url.scheme not in ALLOWED_SCHEMES:
        raise BlockedDestination("Only http and https URLs can be monitored")
    if not host:
        raise BlockedDestination("The URL needs a host name")
    if url.userinfo:
        raise BlockedDestination("URLs containing a username or password are not allowed")
    if host not in get_settings().private_host_allowlist and port not in ALLOWED_PORTS:
        ports = ", ".join(str(p) for p in ALLOWED_PORTS)
        raise BlockedDestination(f"Only these ports are allowed: {ports}")
    return Target(url=url, host=host, port=port)


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:  # ::ffff:127.0.0.1 is really 127.0.0.1
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo:  # tunnels that can hide an IPv4 address
            return False
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    return not any(ip.version == net.version and ip in net for net in EXTRA_BLOCKED_NETWORKS)


async def resolve_safe_ip(target: Target) -> str:
    """Look up the host and return one IP address that is safe to connect to."""
    loop = asyncio.get_running_loop()
    try:
        results = await loop.getaddrinfo(target.host, target.port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise DnsError(target.host) from exc

    # IPv4 first: many free hosts cannot make outgoing IPv6 connections.
    results.sort(key=lambda r: r[0] != socket.AF_INET)
    addresses = [str(r[4][0]) for r in results]
    if not addresses:
        raise DnsError(target.host)

    allowlisted = target.host in get_settings().private_host_allowlist
    # ALL answers must be public. One private answer is enough to refuse.
    if not allowlisted and not all(is_public_ip(a) for a in addresses):
        raise BlockedDestination("That address points to a private or internal network")
    return addresses[0]


def validate_monitor_url(raw: str) -> str:
    """Used when a monitor is saved, to reject bad URLs early with a clear message.

    The same checks run again before every request, because DNS answers can change.
    """
    target = parse_url(raw)
    # A name that does not resolve right now is simply a failing monitor, so allow it.
    with contextlib.suppress(DnsError, TimeoutError):
        asyncio.run(asyncio.wait_for(resolve_safe_ip(target), timeout=5))
    return str(target.url)

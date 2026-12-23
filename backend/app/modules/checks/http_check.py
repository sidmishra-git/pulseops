"""Run one HTTP health check with a hard time limit.

Success means: we got a response within the timeout and its status code equals the
expected one. Everything else is a failure with a short `error_type`. We never store
response bodies or raw error messages.
"""

import asyncio
import ssl
import time
from dataclasses import dataclass

import httpx

from app.config import get_settings
from app.modules.checks.url_guard import (
    BlockedDestination,
    DnsError,
    parse_url,
    resolve_safe_ip,
)

USER_AGENT = "PulseOps-Monitor/1.0"
REDIRECT_CODES = (301, 302, 303, 307, 308)


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    status_code: int | None = None
    latency_ms: int | None = None
    error_type: str | None = None


class TooManyRedirects(Exception):
    pass


def run_check(url: str, method: str, expected_status: int, timeout_sec: float) -> CheckResult:
    """Normal (blocking) function for the worker. asyncio is used inside for the deadline."""
    return asyncio.run(_check_with_deadline(url, method, expected_status, timeout_sec))


async def _check_with_deadline(
    url: str, method: str, expected_status: int, timeout_sec: float
) -> CheckResult:
    started = time.perf_counter()
    try:
        # One overall deadline: DNS, connecting, TLS, redirects and the response together.
        async with asyncio.timeout(timeout_sec):
            status = await _request(url, method, expected_status, timeout_sec)
    except (TimeoutError, httpx.TimeoutException):
        return CheckResult(ok=False, error_type="timeout")
    except BlockedDestination:
        return CheckResult(ok=False, error_type="blocked_destination")
    except DnsError:
        return CheckResult(ok=False, error_type="dns_error")
    except TooManyRedirects:
        return CheckResult(ok=False, error_type="too_many_redirects")
    except httpx.ConnectError as exc:
        return CheckResult(ok=False, error_type=_connect_error_type(exc))
    except (httpx.HTTPError, httpx.InvalidURL):
        return CheckResult(ok=False, error_type="protocol_error")

    latency_ms = round((time.perf_counter() - started) * 1000)
    if status == expected_status:
        return CheckResult(ok=True, status_code=status, latency_ms=latency_ms)
    return CheckResult(
        ok=False, status_code=status, latency_ms=latency_ms, error_type="unexpected_status"
    )


def _connect_error_type(exc: BaseException) -> str:
    cause: BaseException | None = exc
    while cause is not None:
        if isinstance(cause, ssl.SSLError):
            return "tls_error"
        cause = cause.__cause__ or cause.__context__
    return "connection_error"


async def _request(url: str, method: str, expected_status: int, timeout_sec: float) -> int:
    max_redirects = get_settings().max_redirects
    # If you expect a redirect code, we must look at it instead of following it.
    follow = not 300 <= expected_status < 400

    # trust_env=False ignores proxy settings from the environment.
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=timeout_sec
    ) as client:
        current = url
        for _ in range(max_redirects + 1):
            status, location = await _send_one(client, current, method)
            if not (follow and status in REDIRECT_CODES and location):
                return status
            current = str(httpx.URL(current).join(location))  # checked again next loop
    raise TooManyRedirects


async def _send_one(client: httpx.AsyncClient, url: str, method: str) -> tuple[int, str | None]:
    target = parse_url(url)
    ip = await resolve_safe_ip(target)

    # Connect to the IP we just verified, not to the name. Otherwise an attacker's DNS
    # server could answer "public" for our check and "127.0.0.1" a moment later.
    # The Host header and SNI still carry the real name, so websites and TLS
    # certificates keep working.
    request = client.build_request(
        method,
        target.url.copy_with(host=ip),
        headers={"Host": target.url.netloc.decode("ascii"), "User-Agent": USER_AGENT},
        extensions={"sni_hostname": target.host},
    )
    # stream=True and no read(): only the status line and headers are downloaded,
    # so a huge response cannot fill the worker's memory.
    response = await client.send(request, stream=True)
    try:
        return response.status_code, response.headers.get("location")
    finally:
        await response.aclose()

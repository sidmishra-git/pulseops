"""The HTTP check itself, against a local stub server (see conftest.py)."""

import socket

from app.modules.checks import url_guard
from app.modules.checks.http_check import run_check


def check(url, expected=200, method="GET", timeout=3):
    return run_check(url, method, expected, timeout)


def test_expected_status_is_success(stub):
    result = check(f"{stub.url}/ok")
    assert result.ok and result.status_code == 200 and result.latency_ms is not None


def test_other_status_is_failure(stub):
    result = check(f"{stub.url}/missing")
    assert not result.ok
    assert (result.status_code, result.error_type) == (404, "unexpected_status")


def test_expected_error_status_counts_as_success(stub):
    assert check(f"{stub.url}/missing", expected=404).ok


def test_head_requests(stub):
    assert check(f"{stub.url}/ok", method="HEAD").ok
    assert stub.requests[-1][0] == "HEAD"


def test_slow_server_times_out(stub):
    result = check(f"{stub.url}/slow", timeout=0.5)
    assert (result.ok, result.error_type) == (False, "timeout")


def test_redirect_is_followed(stub):
    assert check(f"{stub.url}/redirect").ok


def test_expected_redirect_is_not_followed(stub):
    assert check(f"{stub.url}/redirect", expected=302).ok
    assert len(stub.requests) == 1


def test_redirect_loop_stops(stub):
    assert check(f"{stub.url}/loop").error_type == "too_many_redirects"
    assert len(stub.requests) == 4  # the first request plus three redirects


def test_redirect_to_private_address_is_blocked(stub):
    assert check(f"{stub.url}/to-private").error_type == "blocked_destination"
    assert check(f"{stub.url}/to-metadata").error_type == "blocked_destination"


def test_huge_body_is_never_downloaded(stub):
    assert check(f"{stub.url}/huge").ok


def test_connection_refused():
    # A public-range address is needed to get past SSRF rules, so use the allowlist.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    settings = url_guard.get_settings()
    original = settings.allowed_private_hosts
    settings.allowed_private_hosts = "127.0.0.1"
    try:
        assert check(f"http://127.0.0.1:{port}/").error_type == "connection_error"
    finally:
        settings.allowed_private_hosts = original


def test_private_address_is_never_contacted():
    assert check("http://127.0.0.1:8080/").error_type == "blocked_destination"


def test_dns_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", fail)
    assert check("http://does-not-exist.example/").error_type == "dns_error"


def test_connects_to_the_checked_ip_but_sends_the_real_host_name(stub, monkeypatch):
    """This is what stops DNS rebinding: the name is looked up once, then pinned."""
    lookups = []
    real = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):
        if host == "stub.test":
            lookups.append(host)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
        return real(host, port, *args, **kwargs)

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)
    assert check(f"http://stub.test:{stub.port}/ok").ok
    assert lookups == ["stub.test"]
    assert stub.requests[-1][2] == f"stub.test:{stub.port}"

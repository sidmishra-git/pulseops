"""SSRF protection: which destinations are refused."""

import asyncio
import socket

import pytest

from app.modules.checks import url_guard
from app.modules.checks.url_guard import (
    BlockedDestination,
    DnsError,
    is_public_ip,
    parse_url,
    resolve_safe_ip,
)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.100.100.200",  # metadata on some clouds, "carrier grade NAT" range
        "168.63.129.16",  # Azure platform address
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fd00:ec2::254",
        "::ffff:127.0.0.1",  # IPv4 hidden inside IPv6
        "::ffff:10.0.0.1",
        "64:ff9b::a00:1",  # NAT64 form of 10.0.0.1
        "2002:7f00:1::",  # 6to4 form of 127.0.0.1
    ],
)
def test_internal_addresses_are_not_public(address):
    assert not is_public_ip(address)


@pytest.mark.parametrize("address", ["93.184.215.14", "8.8.8.8", "2606:4700:4700::1111"])
def test_normal_addresses_are_public(address):
    assert is_public_ip(address)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/",
        "file:///etc/passwd",
        "gopher://example.com/",
        "http://user:password@example.com/",
        "http://example.com:6379/",  # Redis port
        "http://example.com:5432/",
        "http://",
        "not a url",
    ],
)
def test_bad_urls_are_refused(url):
    with pytest.raises(BlockedDestination):
        parse_url(url)


def resolve(url):
    return asyncio.run(resolve_safe_ip(parse_url(url)))


def fake_dns(monkeypatch, *addresses):
    def getaddrinfo(host, port, *args, **kwargs):
        if not addresses:
            raise socket.gaierror("no such host")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addresses]

    monkeypatch.setattr(url_guard.socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://2130706433/",  # 127.0.0.1 written as one number
        "http://169.254.169.254/latest/meta-data/",
    ],
)
def test_internal_destinations_are_blocked(url):
    with pytest.raises((BlockedDestination, DnsError)):
        resolve(url)


def test_name_pointing_to_private_address_is_blocked(monkeypatch):
    fake_dns(monkeypatch, "10.0.0.5")
    with pytest.raises(BlockedDestination):
        resolve("http://innocent-looking.example/")


def test_one_private_answer_among_public_ones_is_enough_to_block(monkeypatch):
    fake_dns(monkeypatch, "93.184.215.14", "127.0.0.1")
    with pytest.raises(BlockedDestination):
        resolve("http://mixed.example/")


def test_unknown_host_is_a_dns_error(monkeypatch):
    fake_dns(monkeypatch)
    with pytest.raises(DnsError):
        resolve("http://nowhere.example/")


def test_private_allowlist_is_ignored_in_production(monkeypatch):
    settings = url_guard.get_settings()
    monkeypatch.setattr(settings, "allowed_private_hosts", "localhost")
    assert "localhost" in settings.private_host_allowlist
    monkeypatch.setattr(settings, "app_env", "production")
    assert settings.private_host_allowlist == frozenset()
    with pytest.raises(BlockedDestination):
        resolve("http://localhost/")

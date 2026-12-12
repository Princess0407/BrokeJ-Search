from __future__ import annotations

from cairn.llm.locality import classify_host


def test_loopback_ipv4() -> None:
    assert classify_host("http://127.0.0.1:11434/v1") == "loopback"


def test_loopback_hostname() -> None:
    assert classify_host("http://localhost:11434/v1") == "loopback"


def test_rfc1918_10() -> None:
    assert classify_host("http://10.0.0.5:11434/v1") == "rfc1918"


def test_rfc1918_192() -> None:
    assert classify_host("http://192.168.1.50:11434/v1") == "rfc1918"


def test_public_ip() -> None:
    assert classify_host("http://93.184.216.34/v1") == "public"


def test_unresolvable_hostname_fails_closed() -> None:
    assert classify_host("http://this-host-does-not-exist.invalid/v1") == "public"

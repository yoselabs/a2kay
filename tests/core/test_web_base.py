"""The web base: where the owner's web UI is reached from, fixed when the server starts (a2kay-x7av)."""

from __future__ import annotations

import pytest

from a2kay.core.web_base import startup_web_url


@pytest.mark.parametrize(
    ("host", "port", "override", "expected"),
    [
        ("127.0.0.1", 7842, None, "http://127.0.0.1:7842"),
        ("localhost", 9000, None, "http://localhost:9000"),
        ("0.0.0.0", 7842, None, "http://127.0.0.1:7842"),  # a wildcard bind is no address to open
        ("::", 7842, None, "http://127.0.0.1:7842"),
        ("::1", 7842, None, "http://[::1]:7842"),
        ("", 7842, None, "http://127.0.0.1:7842"),
        # the override wins, normalised: behind the operator's proxy it is the public address
        ("127.0.0.1", 7842, "https://kay.example.com/", "https://kay.example.com"),
        ("127.0.0.1", 7842, "  https://example.com/kay// ", "https://example.com/kay"),
        ("127.0.0.1", 7842, "", "http://127.0.0.1:7842"),  # empty is absent
        ("127.0.0.1", 7842, "   ", "http://127.0.0.1:7842"),
    ],
)
def test_the_startup_base_is_the_bind_address_and_the_override_wins(host: str, port: int, override: str | None, expected: str) -> None:
    assert startup_web_url(host, port, override=override) == expected

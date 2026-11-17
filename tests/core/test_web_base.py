"""The web base: where the web UI is reached from, as the caller reached this server (a2kay-es7d)."""

from __future__ import annotations

import pytest

from a2kay.core.web_base import web_base


@pytest.mark.parametrize(
    ("headers", "override", "expected"),
    [
        ({"host": "localhost:7842"}, None, "http://localhost:7842"),
        ({"host": "127.0.0.1:7842"}, None, "http://127.0.0.1:7842"),
        ({"host": "kay.example.com", "x-forwarded-proto": "https"}, None, "https://kay.example.com"),
        ({"host": "kay.example.com", "x-forwarded-proto": "HTTPS, http"}, None, "https://kay.example.com"),  # a chain: the first hop
        ({"host": "kay.example.com", "x-forwarded-proto": "https", "x-forwarded-prefix": "/kay"}, None, "https://kay.example.com/kay"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "/kay/"}, None, "http://kay.example.com/kay"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "/"}, None, "http://kay.example.com"),
        ({"host": "[::1]:7842"}, None, "http://[::1]:7842"),
        # what a caller can put in a header is data, never part of the address
        ({"host": "kay.example.com", "x-forwarded-proto": "javascript"}, None, "http://kay.example.com"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "kay"}, None, "http://kay.example.com"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "/a b"}, None, "http://kay.example.com"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "/a?x=1#y"}, None, "http://kay.example.com"),
        ({"host": "kay.example.com", "x-forwarded-prefix": "//evil.example"}, None, "http://kay.example.com"),
        ({"host": "bad host"}, None, None),
        ({"host": ""}, None, None),
        ({}, None, None),  # no request: stdio, a job, a test
        # the override wins, normalised
        ({"host": "localhost:7842"}, "https://kay.example.com/", "https://kay.example.com"),
        ({}, "  https://example.com/kay// ", "https://example.com/kay"),
        ({"host": "localhost:7842"}, "", "http://localhost:7842"),  # empty is absent
        ({"host": "localhost:7842"}, "   ", "http://localhost:7842"),
    ],
)
def test_the_base_is_built_from_the_request_and_the_override_wins(
    headers: dict[str, str], override: str | None, expected: str | None
) -> None:
    assert web_base(headers, override=override) == expected

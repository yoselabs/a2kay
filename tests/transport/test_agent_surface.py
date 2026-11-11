"""The allowed hosts, as `serve` reads them from its environment (ADR 0066)."""

from __future__ import annotations

import pytest

from a2kay.transport.agent_surface import allowed_hosts


@pytest.mark.parametrize(
    ("value", "hosts"),
    [
        (None, []),
        ("", []),
        ("a2kay", ["a2kay"]),
        ("a2kay, kay-box.lan ,,", ["a2kay", "kay-box.lan"]),
    ],
)
def test_the_allowed_hosts_are_a_comma_list(value: str | None, hosts: list[str]) -> None:
    env = {} if value is None else {"A2KAY_ALLOWED_HOSTS": value}
    assert allowed_hosts(env) == hosts

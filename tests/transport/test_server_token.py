"""The auth mode and the allowed hosts, as `serve` reads them from its environment (ADR 0066)."""

from __future__ import annotations

import pytest

from a2kay.transport.server_token import AuthModeError, allowed_hosts, auth_mode


@pytest.mark.parametrize(
    ("env", "mode"),
    [
        ({}, "token"),
        ({"A2KAY_AUTH": ""}, "token"),
        ({"A2KAY_AUTH": "token"}, "token"),
        ({"A2KAY_AUTH": "network"}, "network"),
        ({"A2KAY_AUTH": " network "}, "network"),
    ],
)
def test_the_auth_mode_is_token_unless_network_is_named(env: dict[str, str], mode: str) -> None:
    assert auth_mode(env) == mode


@pytest.mark.parametrize("value", ["open", "Network", "none", "token,network"])
def test_an_auth_mode_a2kay_does_not_know_is_refused_naming_the_accepted_ones(value: str) -> None:
    with pytest.raises(AuthModeError, match="accepted: token, network"):
        auth_mode({"A2KAY_AUTH": value})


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

from __future__ import annotations

import errno
import socket
import ssl

import pytest

from a2kay.services.jobs.outages import network_failure


@pytest.mark.parametrize(
    ("error", "network"),
    [
        (socket.gaierror(-2, "private endpoint"), True),
        (ConnectionRefusedError(errno.ECONNREFUSED, "private endpoint"), True),
        (OSError(errno.ENETUNREACH, "private endpoint"), True),
        (OSError(errno.EHOSTUNREACH, "private endpoint"), True),
        (TimeoutError("private endpoint"), True),
        (FileNotFoundError("private file"), False),
        (PermissionError("private file"), False),
        (ssl.SSLCertVerificationError("bad certificate"), False),
        (RuntimeError("DNS lookup failed: connection refused"), False),
        (ExceptionGroup("snapshots", [socket.gaierror(-2, "private"), TimeoutError()]), True),
        (ExceptionGroup("snapshots", [socket.gaierror(-2, "private"), PermissionError()]), False),
    ],
)
def test_network_failures_use_types_and_all_group_members(error: Exception, *, network: bool) -> None:
    assert network_failure(error) is network
    wrapped = RuntimeError("archive aborted")
    wrapped.__cause__ = error
    assert network_failure(wrapped) is network


def test_a_cycle_in_an_exception_chain_is_not_a_network_failure() -> None:
    error = RuntimeError("cycle")
    error.__cause__ = error
    assert not network_failure(error)

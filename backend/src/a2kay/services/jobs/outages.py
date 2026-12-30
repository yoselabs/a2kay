from __future__ import annotations

import errno
import socket
from datetime import timedelta

from pydantic import TypeAdapter

NETWORK_GRACE = timedelta(hours=4)
_EXCEPTIONS: TypeAdapter[tuple[BaseException, ...]] = TypeAdapter(tuple[BaseException, ...], config={"arbitrary_types_allowed": True})
_NETWORK_ERRNOS = frozenset(
    {errno.ECONNREFUSED, errno.ECONNRESET, errno.ECONNABORTED, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ETIMEDOUT}
)


def network_failure(exc: BaseException, seen: frozenset[int] = frozenset()) -> bool:
    if id(exc) in seen:
        return False
    seen |= {id(exc)}
    children = getattr(exc, "exceptions", None)
    if isinstance(children, tuple) and children:
        return all(network_failure(child, seen) for child in _EXCEPTIONS.validate_python(children))
    cause = exc.__cause__ or exc.__context__
    if cause is not None:
        return network_failure(cause, seen)
    reason = getattr(exc, "reason", None)
    if isinstance(reason, BaseException):
        return network_failure(reason, seen)
    return isinstance(exc, (socket.gaierror, TimeoutError, ConnectionError)) or (isinstance(exc, OSError) and exc.errno in _NETWORK_ERRNOS)


def network_run(result: object) -> bool:
    return isinstance(result, dict) and result.get("network_outage") is True

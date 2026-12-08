"""The small objects that say which snapshots a session has: ``sessions/<session id>/<snapshot sha256>.json``.

A store never replaces an object, so a list of a session's snapshots cannot be one growing file. It is a prefix instead:
the archive writes one marker per snapshot (content fixed by the snapshot, so a repeat is a no-op), and a reader lists the prefix.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

from any_objectstore import KeyExistsDifferentError

if TYPE_CHECKING:
    from any_objectstore import ObjectStore


class _MarkerBody(TypedDict):
    """A marker object as it is stored."""

    session: str
    snapshot: str
    size: int
    transcript_bytes: int


@dataclass(frozen=True)
class Marker:
    session: str
    snapshot: str  # sha256 of the tar.zst
    size: int  # bytes of the tar.zst
    transcript_bytes: int  # bytes of the session's own transcript when it was taken: a later snapshot of a session is the larger


def snapshot_key(sha256: str) -> str:
    return f"snapshots/{sha256}.tar.zst"


def marker_key(session: str, sha256: str) -> str:
    return f"sessions/{session}/{sha256}.json"


def facts_key(session: str, sha256: str) -> str:
    return f"facts/{session}/{sha256}.json"


def put_facts(store: ObjectStore, session: str, sha256: str, data: bytes) -> None:
    """The snapshot's facts. A snapshot's facts are written once: if another run already wrote them, the first stands."""
    try:
        store.put(facts_key(session, sha256), data)
    except KeyExistsDifferentError:
        return


def put_marker(store: ObjectStore, marker: Marker) -> None:
    body = json.dumps(
        {"session": marker.session, "snapshot": marker.snapshot, "size": marker.size, "transcript_bytes": marker.transcript_bytes},
        sort_keys=True,
    )
    store.put(marker_key(marker.session, marker.snapshot), body.encode())


def latest_marker(store: ObjectStore, session: str) -> Marker | None:
    """The session's most recent snapshot: the one whose transcript was longest (a session only grows)."""
    found: list[Marker] = []
    for info in store.list(f"sessions/{session}/"):
        data: _MarkerBody = json.loads(store.read(info.key))
        found.append(Marker(data["session"], data["snapshot"], data["size"], data["transcript_bytes"]))
    if not found:
        return None
    return max(found, key=lambda m: (m.transcript_bytes, m.snapshot))

"""SpokeClient — the loopback ctx's TCP transport (sunset).

Unit-level: the version handshake (pure), the ``type_``/``id_`` → wire-alias
mapping, success decoding, and typed-error → :class:`JobSpokeError`, all against
a fake FastMCP client (no socket). The real UDS round-trip through a live
internal server + lease auth is covered by the re-homed e2e (``test_spoke`` /
``test_job_loopback_e2e``).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

import a2kay
from a2kay.services.jobs import spoke_client as sc
from a2kay.services.jobs.spoke_client import (
    JobSpokeError,
    JobVersionError,
    SpokeClient,
    check_version,
)

# --- the version handshake (Invariant A) -----------------------------------


def test_check_version_same_major_ok() -> None:
    check_version("0.1.0", "0.1.0")
    check_version("0.1.0", "0.9.5")  # same major (0) — compatible


def test_check_version_missing_server_version_tolerated() -> None:
    check_version("0.1.0", None)


def test_check_version_major_mismatch_raises_clear_message() -> None:
    with pytest.raises(JobVersionError) as exc:
        check_version("0.1.0", "1.4.2")
    assert "incompatible major version" in str(exc.value)


# --- a fake FastMCP client (async surface, no socket) -----------------------


class _FakeResult:
    def __init__(self, *, data: Any = None, is_error: bool = False, prose: str | None = None) -> None:
        self.data = data
        self.is_error = is_error
        self.content = [SimpleNamespace(text=prose)] if prose is not None else []
        self.structured_content: dict[str, Any] | None = {"error": {"kind": "_Boom"}} if is_error else None


class _FakeClient:
    def __init__(self, *, version: str = "0.1.0", result: _FakeResult | None = None) -> None:
        self.initialize_result = SimpleNamespace(serverInfo=SimpleNamespace(version=version))
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._result = result or _FakeResult(data={"ok": True})

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def call_tool(self, name: str, args: dict[str, Any], *, raise_on_error: bool = True) -> _FakeResult:
        self.calls.append((name, args))
        return self._result


def _client_with(monkeypatch: pytest.MonkeyPatch, fake: _FakeClient) -> SpokeClient:
    monkeypatch.setattr(sc.mcp_endpoint, "connect", lambda *_a, **_k: fake)
    return SpokeClient("http://spoke/mcp/", "tok")


def test_invoke_maps_type_id_onto_wire_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeClient(result=_FakeResult(data={"uri": "note/x"}))
    client = _client_with(monkeypatch, fake)
    try:
        out = client.invoke("entity_read", type_="note", id_="x")
    finally:
        client.close()
    assert out == {"uri": "note/x"}
    name, args = fake.calls[0]
    assert name == "entity_read"
    assert args == {"type": "note", "id": "x"}  # type_/id_ mapped to the wire alias


def test_invoke_passes_non_alias_kwargs_verbatim(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeClient(result=_FakeResult(data={"uri": "note/x"}))
    client = _client_with(monkeypatch, fake)
    try:
        client.invoke("entity_create", type_="note", id_="x", slug="x", frontmatter={"title": "T"})
    finally:
        client.close()
    _name, args = fake.calls[0]
    assert args == {"type": "note", "id": "x", "slug": "x", "frontmatter": {"title": "T"}}


def test_model_return_decodes_to_the_clean_dict(monkeypatch: pytest.MonkeyPatch) -> None:
    # A verb returning a pydantic model surfaces as `.data` = a reconstructed
    # model + `.structured_content` = the clean dict; the adapter must hand the
    # dict to ctx re-hydration, not the model.
    class _Root(BaseModel):
        id: str
        title: str

    result = _FakeResult(data=_Root(id="200", title="Spoke"))
    result.structured_content = {"id": "200", "title": "Spoke"}
    client = _client_with(monkeypatch, _FakeClient(result=result))
    try:
        out = client.invoke("entity_read", type_="project", id_="200")
    finally:
        client.close()
    assert out == {"id": "200", "title": "Spoke"}


def test_list_return_decodes_to_the_bare_list(monkeypatch: pytest.MonkeyPatch) -> None:
    # A verb returning a list surfaces as `.data` = the bare list (structured
    # wraps it as {"result": [...]}); the adapter keeps the list.
    result = _FakeResult(data=[{"a": 1}, {"a": 2}])
    result.structured_content = {"result": [{"a": 1}, {"a": 2}]}
    client = _client_with(monkeypatch, _FakeClient(result=result))
    try:
        out = client.invoke("graph_broken_refs")
    finally:
        client.close()
    assert out == [{"a": 1}, {"a": 2}]


def test_typed_error_becomes_jobspokeerror_with_prose(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeClient(result=_FakeResult(is_error=True, prose="Input error (_NotFound): nope"))
    client = _client_with(monkeypatch, fake)
    try:
        with pytest.raises(JobSpokeError) as exc:
            client.invoke("entity_read", type_="note", id_="missing")
    finally:
        client.close()
    assert "_NotFound" in str(exc.value)


def test_incompatible_serve_version_refused_on_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeClient(version="2.0.0")  # a major ahead of a2kay 0.x
    client = _client_with(monkeypatch, fake)
    with pytest.raises(JobVersionError):
        client.invoke("entity_read", type_="note", id_="x")
    client.close()


def test_client_version_is_the_running_a2kay(monkeypatch: pytest.MonkeyPatch) -> None:
    # A same-major server never trips the handshake — pins that the client side
    # of the check is a2kay's own __version__, not a hardcoded string.
    fake = _FakeClient(version=a2kay.__version__)
    client = _client_with(monkeypatch, fake)
    try:
        client.invoke("entity_read", type_="note", id_="x")
    finally:
        client.close()

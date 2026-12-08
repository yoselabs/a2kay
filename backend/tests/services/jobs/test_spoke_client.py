"""SpokeClient — the loopback ctx's TCP transport (sunset).

Unit-level: the version handshake (pure), the ``type_``/``id_`` → wire-alias
mapping, success decoding, and typed-error → :class:`JobSpokeError`, all against
a fake FastMCP client (no socket). The real UDS round-trip through a live
internal server + lease auth is covered by the re-homed e2e (``test_spoke`` /
``test_job_loopback_e2e``).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

import a2kay
from a2kay.core.typed_errors import NotFoundError, VersionConflictError
from a2kay.services.jobs import spoke_client as sc
from a2kay.services.jobs.spoke_client import (
    JobSpokeError,
    JobVersionError,
    SpokeClient,
    check_version,
)
from tests._helpers import dig

# --- the version handshake (Invariant A) -----------------------------------


def test_check_version_missing_server_version_tolerated() -> None:
    check_version("0.1.0", None)


def test_check_version_major_mismatch_raises_clear_message() -> None:
    with pytest.raises(JobVersionError) as exc:
        check_version("0.1.0", "1.4.2")
    assert "incompatible major version" in str(exc.value)


# --- a fake FastMCP client (async surface, no socket) -----------------------


class _FakeResult:
    def __init__(self, *, data: object = None, is_error: bool = False, prose: str | None = None) -> None:
        self.data = data
        self.is_error = is_error
        self.content = [SimpleNamespace(text=prose)] if prose is not None else []
        self.structured_content: dict[str, object] | None = {"error": {"kind": "_Boom"}} if is_error else None


class _FakeClient:
    def __init__(self, *, version: str = "0.1.0", result: _FakeResult | None = None) -> None:
        self.initialize_result = SimpleNamespace(serverInfo=SimpleNamespace(version=version))
        self.calls: list[tuple[str, dict[str, object]]] = []
        self._result = result or _FakeResult(data={"ok": True})

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def call_tool(self, name: str, args: dict[str, object], *, raise_on_error: bool = True) -> _FakeResult:
        self.calls.append((name, args))
        return self._result


def _client_with(monkeypatch: pytest.MonkeyPatch, fake: _FakeClient) -> SpokeClient:
    monkeypatch.setattr(sc.mcp_endpoint, "connect", lambda *_a, **_k: fake)
    return SpokeClient("http://spoke/mcp/", "tok")


@pytest.mark.parametrize(
    ("verb", "kwargs", "wire_args"),
    [
        pytest.param(
            "entity_create",
            {"type_": "note", "id_": "x", "title": "T"},
            {"type": "note", "id": "x", "title": "T"},  # type_/id_ mapped to the wire alias
            id="maps-type-id-onto-wire-aliases",
        ),
        pytest.param(
            "entity_update",
            {"ref": "note/x", "version": "v1", "fields": {"status": "open"}},
            {"ref": "note/x", "version": "v1", "fields": {"status": "open"}},
            id="passes-non-alias-kwargs-verbatim",
        ),
    ],
)
def test_invoke_sends_kwargs_under_their_wire_names(
    monkeypatch: pytest.MonkeyPatch, verb: str, kwargs: dict[str, object], wire_args: dict[str, object]
) -> None:
    fake = _FakeClient(result=_FakeResult(data={"ref": "note/x"}))
    client = _client_with(monkeypatch, fake)
    try:
        out = client.invoke(verb, **kwargs)
    finally:
        client.close()
    assert out == {"ref": "note/x"}
    assert fake.calls == [(verb, wire_args)]


class _Root(BaseModel):
    id: str
    title: str


@dataclass
class _Page:
    """What FastMCP builds as `.data` for a verb with an output schema (search): a plain dataclass, not a pydantic model."""

    items: list[dict[str, object]]


@dataclass
class _Deleted:
    ref: str
    dangling_referrers: list[str]


def _returning(data: object, structured: dict[str, object]) -> _FakeResult:
    result = _FakeResult(data=data)
    result.structured_content = structured
    return result


@pytest.mark.parametrize(
    ("result", "verb", "kwargs", "expected"),
    [
        # A verb returning a pydantic model surfaces as `.data` = a reconstructed
        # model + `.structured_content` = the clean dict; the adapter must hand the
        # dict to ctx re-hydration, not the model.
        pytest.param(
            _returning(_Root(id="200", title="Spoke"), {"id": "200", "title": "Spoke"}),
            "entity_read",
            {"type_": "project", "id_": "200"},
            {"id": "200", "title": "Spoke"},
            id="model-return-decodes-to-the-clean-dict",
        ),
        # `.data` of a verb with an output schema is a dataclass; ctx rehydration needs the dict, or a job
        # reads `hit.ref` on a dict (match-evidence, 2026-11-10).
        pytest.param(
            _returning(_Page(items=[{"ref": "project/9"}]), {"items": [{"ref": "project/9"}]}),
            "search_search",
            {"query": "pier"},
            {"items": [{"ref": "project/9"}]},
            id="dataclass-return-decodes-to-the-clean-dict",
        ),
        # A verb that returns one model or a batch has a union output: structured_content wraps it as
        # {"result": {...}} while `.data` is the model itself, so the wrapper must come off.
        pytest.param(
            _returning(_Deleted(ref="ask/1", dangling_referrers=[]), {"result": {"ref": "ask/1", "dangling_referrers": []}}),
            "entity_delete",
            {"ref": "ask/1"},
            {"ref": "ask/1", "dangling_referrers": []},
            id="dataclass-return-under-a-result-wrapper-is-unwrapped",
        ),
        # A verb returning a list surfaces as `.data` = the bare list (structured
        # wraps it as {"result": [...]}); the adapter keeps the list.
        pytest.param(
            _returning([{"a": 1}, {"a": 2}], {"result": [{"a": 1}, {"a": 2}]}),
            "graph_broken_refs",
            {},
            [{"a": 1}, {"a": 2}],
            id="list-return-decodes-to-the-bare-list",
        ),
    ],
)
def test_a_return_decodes_to_the_clean_value(
    monkeypatch: pytest.MonkeyPatch, result: _FakeResult, verb: str, kwargs: dict[str, object], expected: object
) -> None:
    client = _client_with(monkeypatch, _FakeClient(result=result))
    try:
        out = client.invoke(verb, **kwargs)
    finally:
        client.close()
    assert out == expected


def _failing(envelope: dict[str, object] | None, prose: str = "nope") -> _FakeResult:
    result = _FakeResult(is_error=True, prose=prose)
    result.structured_content = {"error": envelope} if envelope is not None else None
    return result


def _v2(code: str, **details: object) -> dict[str, object]:
    return {
        "code": code,
        "message": f"{code}: nope",
        "hint": "do the thing",
        "retryable": False,
        "details": details,
        "envelope_version": "2",
    }


def test_a_typed_error_is_raised_in_the_job_as_its_own_class(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client_with(monkeypatch, _FakeClient(result=_failing(_v2("not_found", ref="note/missing"))))
    try:
        with pytest.raises(NotFoundError) as exc:
            client.invoke("entity_read", ref="note/missing")
    finally:
        client.close()
    assert str(exc.value) == "not_found: nope"
    assert exc.value.details == {"ref": "note/missing"}
    assert exc.value.hint == "do the thing"


def test_a_stale_version_over_the_spoke_carries_current(monkeypatch: pytest.MonkeyPatch) -> None:
    current = {"ref": "note/acme", "type": "note", "id": "acme", "title": "Acme", "fields": {}, "body": "", "meta": {"version": "def"}}
    envelope = {**_v2("version_conflict", expected="abc", actual="def", current=current), "retryable": True}
    client = _client_with(monkeypatch, _FakeClient(result=_failing(envelope)))
    try:
        with pytest.raises(VersionConflictError) as exc:
            client.invoke("entity_update", ref="note/acme", version="abc")
    finally:
        client.close()
    assert dig(exc.value.details, "current", "meta", "version") == "def"
    assert exc.value.retryable is True


def test_an_unknown_code_is_jobspokeerror_with_the_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    envelope = _v2("from_a_newer_server")
    client = _client_with(monkeypatch, _FakeClient(result=_failing(envelope)))
    try:
        with pytest.raises(JobSpokeError) as exc:
            client.invoke("entity_read", ref="note/x")
    finally:
        client.close()
    assert exc.value.envelope == envelope


def test_an_error_without_an_envelope_is_jobspokeerror_with_prose(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client_with(monkeypatch, _FakeClient(result=_failing(None, prose="something broke")))
    try:
        with pytest.raises(JobSpokeError, match="something broke"):
            client.invoke("entity_read", ref="note/x")
    finally:
        client.close()


def test_incompatible_serve_version_refused_on_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeClient(version="2.0.0")  # a major ahead of a2kay 0.x
    client = _client_with(monkeypatch, fake)
    with pytest.raises(JobVersionError):
        client.invoke("entity_read", ref="note/x")
    client.close()


def test_client_version_is_the_running_a2kay(monkeypatch: pytest.MonkeyPatch) -> None:
    # A same-major server never trips the handshake — pins that the client side
    # of the check is a2kay's own __version__, not a hardcoded string.
    fake = _FakeClient(version=a2kay.__version__)
    client = _client_with(monkeypatch, fake)
    try:
        client.invoke("entity_read", ref="note/x")
    finally:
        client.close()

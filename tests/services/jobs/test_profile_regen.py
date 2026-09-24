"""Unit test for the bundled profile_regen job's run(ctx) logic (profile-regen).

Drives the job against a fake ctx (stub LLM, recorded calls): it reads the kernel,
gathers backlinks + recent activity, writes the distilled overlay via
``ctx.write_distilled``, NEVER calls ``ctx.update`` (no kernel mutation), and
returns terse counts. A vault with no kernel is a clean no-op.
"""

from __future__ import annotations

from typing import Any, override

from page_tsv import Page

from a2kay.bootstrap.jobs import profile_regen
from a2kay.core.typed_errors import NotFoundError
from a2kay.wire.models import EntityRead, EntitySummary, WriteResult
from tests._helpers import FakeCtxBase


def _Read(body: str) -> EntityRead:  # noqa: N802 — reads as the class it replaced
    """The wire model the real `ctx.read` returns — see `test_project_attachment`."""
    return EntityRead(uri="kay://entity/profile/me", type="profile", id="me", path="Profile/me.md", frontmatter={}, body=body, version="v1")


class _GraphFacade:
    def __init__(self, backlinks: list[dict[str, Any]]) -> None:
        self._backlinks = backlinks

    def backlinks(self, **_kwargs: Any) -> list[dict[str, Any]]:
        return self._backlinks


class _StubLLM:
    name = "stub"

    def __init__(self, out: str) -> None:
        self._out = out
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.prompts.append(prompt)
        return self._out

    def available(self) -> bool:
        return True


class _FakeCtx(FakeCtxBase):
    def __init__(self, *, kernel: str | None, backlinks: list[dict[str, Any]], notes: list[str], llm_out: str) -> None:
        self._kernel = kernel
        self.graph = _GraphFacade(backlinks)
        self._notes = notes
        self.llm = _StubLLM(llm_out)
        self.written: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []

    @override
    def read(self, *, type_: str, id_: str) -> EntityRead:
        if self._kernel is None:
            msg = "profile kernel not found"
            raise NotFoundError(msg)
        return _Read(self._kernel)

    @override
    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> Page[EntitySummary]:
        items = [
            EntitySummary(uri=f"kay://entity/note/{i}", type="note", id=str(i), title=t, path=f"Notes/{i}.md")
            for i, t in enumerate(self._notes)
        ]
        return Page(items=items, next_cursor=None)

    @override
    def write_distilled(self, **kwargs: Any) -> None:
        self.written.append(kwargs)

    @override
    def update(self, **kwargs: Any) -> WriteResult:  # pragma: no cover - must never be called
        self.updated.append(kwargs)
        return WriteResult(uri="kay://entity/profile/me", path="Profile/me.md", version="v2")


def test_regen_distills_and_writes_the_overlay_without_touching_the_kernel() -> None:
    ctx = _FakeCtx(
        kernel="Robin is a pragmatic navigator.",
        backlinks=[{"source_uri": "kay://entity/project/136", "edge_type": "project", "origin": "frontmatter"}],
        notes=["a note", "another note"],
        llm_out="  Robin builds knowledge substrates.  ",
    )

    result = profile_regen.run(ctx)

    assert len(ctx.written) == 1
    written = ctx.written[0]
    assert written["type_"] == "profile" and written["id_"] == "me"
    assert written["body"] == "Robin builds knowledge substrates."  # stripped
    assert ctx.updated == [], "the job must never mutate the kernel"
    assert result["distilled"] is True
    assert result["kernel_chars"] == len("Robin is a pragmatic navigator.")
    assert result["backlinks"] == 1
    assert result["recent"] == 2
    assert result["distilled_chars"] == len("Robin builds knowledge substrates.")
    # The kernel + backlinks are reflected into the prompt.
    assert "pragmatic navigator" in ctx.llm.prompts[0]
    assert "project/136" in ctx.llm.prompts[0]


def test_regen_is_a_noop_without_a_kernel() -> None:
    ctx = _FakeCtx(kernel=None, backlinks=[], notes=[], llm_out="should not be called")

    result = profile_regen.run(ctx)

    assert result == {"distilled": False, "reason": "no_kernel"}
    assert ctx.written == []
    assert ctx.llm.prompts == [], "no kernel → the LLM is never invoked"

"""Unit test for the bundled profile_regen job's run(ctx) logic (profile-regen).

Drives the job against a fake ctx (stub LLM, recorded calls): it reads the kernel,
gathers backlinks + recent activity, writes the distilled overlay via
``ctx.write_distilled``, NEVER calls ``ctx.update`` (no kernel mutation), and
returns terse counts. A vault with no kernel is a clean no-op.
"""

from __future__ import annotations

from typing import Any

from a2kay.bootstrap.jobs import profile_regen


class _Exists:
    def __init__(self, exists: bool) -> None:
        self.exists = exists


class _Read:
    def __init__(self, body: str) -> None:
        self.body = body


class _Item:
    def __init__(self, title: str) -> None:
        self.title = title


class _Page:
    def __init__(self, items: list[_Item]) -> None:
        self.items = items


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


class _FakeCtx:
    def __init__(self, *, kernel: str | None, backlinks: list[dict[str, Any]], notes: list[str], llm_out: str) -> None:
        self._kernel = kernel
        self.graph = _GraphFacade(backlinks)
        self._notes = notes
        self.llm = _StubLLM(llm_out)
        self.written: list[dict[str, Any]] = []
        self.updated: list[dict[str, Any]] = []

    def exists(self, *, kind: str, id: str) -> _Exists:
        return _Exists(self._kernel is not None)

    def read(self, *, kind: str, id: str) -> _Read:
        assert self._kernel is not None
        return _Read(self._kernel)

    def list(self, *, kind: str, limit: int = 50, cursor: str | None = None) -> _Page:
        return _Page([_Item(t) for t in self._notes])

    def write_distilled(self, **kwargs: Any) -> None:
        self.written.append(kwargs)

    def update(self, **kwargs: Any) -> None:  # pragma: no cover - must never be called
        self.updated.append(kwargs)


def test_regen_distills_and_writes_the_overlay_without_touching_the_kernel() -> None:
    ctx = _FakeCtx(
        kernel="Robin is a pragmatic navigator.",
        backlinks=[{"source_uri": "kay://entity/project/136", "edge_kind": "project", "origin": "frontmatter"}],
        notes=["a note", "another note"],
        llm_out="  Robin builds knowledge substrates.  ",
    )

    result = profile_regen.run(ctx)

    assert len(ctx.written) == 1
    written = ctx.written[0]
    assert written["kind"] == "profile" and written["id"] == "me"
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

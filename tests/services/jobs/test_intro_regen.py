"""intro-regen job — distills the active-context overlay from recent activity.

Drives the bundled ``bootstrap/jobs/intro_regen.py`` ``run(ctx)`` against a stub
ctx (stub llm + list + graph, recording ``write_context_overlay``). Asserts it
distills recent activity into the overlay, touches no entity, and is a clean
no-op on an empty vault. The live LLM path is exercised here via the stub; the
real claude-code-cli adapter is tested separately.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_JOB_PATH = Path(__file__).resolve().parents[3] / "src" / "a2kay" / "bootstrap" / "jobs" / "intro_regen.py"


def _load_job() -> Any:
    spec = importlib.util.spec_from_file_location("intro_regen_under_test", _JOB_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _StubLLM:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.reply


class _StubCtx:
    """Records writes; forbids entity mutation."""

    def __init__(self, *, items: list[Any], reply: str = "Active focus brief.") -> None:
        self._items = items
        self.llm = _StubLLM(reply)
        self.graph = SimpleNamespace(broken_refs=list)
        self.overlay_writes: list[dict[str, Any]] = []
        self.mutations: list[str] = []

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> Any:
        return SimpleNamespace(items=self._items[:limit])

    def write_context_overlay(self, **kwargs: Any) -> Any:
        self.overlay_writes.append(kwargs)
        return SimpleNamespace(path=".a2kay/context.distilled.md")

    # Any entity mutation is a contract violation for this job.
    def create(self, **_k: Any) -> Any:
        self.mutations.append("create")

    def update(self, **_k: Any) -> Any:
        self.mutations.append("update")

    def move(self, **_k: Any) -> Any:
        self.mutations.append("move")

    def delete(self, **_k: Any) -> Any:
        self.mutations.append("delete")


def test_job_distills_recent_activity_into_the_overlay() -> None:
    job = _load_job()
    items = [SimpleNamespace(title=f"Note {i}") for i in range(5)]
    ctx = _StubCtx(items=items, reply="Currently shipping discovery.")

    result = job.run(ctx)

    assert ctx.llm.prompts, "the job must call the LLM"
    assert ctx.overlay_writes == [{"body": "Currently shipping discovery."}]
    assert result["distilled"] is True
    assert ctx.mutations == [], "the job must not mutate any entity"


def test_empty_vault_is_a_clean_no_op() -> None:
    job = _load_job()
    ctx = _StubCtx(items=[])

    result = job.run(ctx)

    assert result["distilled"] is False
    assert ctx.overlay_writes == []
    assert ctx.mutations == []


def test_job_metadata_is_schedule_only_no_triggers() -> None:
    job = _load_job()
    meta = job.__a2kay_job__
    assert meta["name"] == "intro-regen"
    assert meta["schedule"]
    assert "llm" in meta["needs"]
    assert not meta.get("triggers"), "intro-regen is a periodic digest — no change-event triggers"

"""Helpers importable from every test module.

Separate from `conftest.py` because these are plain functions, not fixtures —
`tests` is a package, so `from tests._helpers import run` resolves from any
subdirectory.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from a2kay.core.schema import FieldSpec
from a2kay.core.uri import inline_uri
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from collections.abc import Coroutine, Sequence

    from a2kay.core.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter

T = TypeVar("T")


def run(coro: Coroutine[Any, Any, T]) -> T:
    """Drive one coroutine to completion on a fresh event loop.

    a2kay's verbs are `async def` and the suite drives them with `asyncio.run`
    rather than pytest-asyncio (AGENTS.md §2). This existed as 28 byte-identical
    private copies before it existed once.

    Typed over `Coroutine`, not `Awaitable`: `asyncio.run` accepts only a
    coroutine, so the looser annotation would type-check calls that fail at
    runtime.
    """
    return asyncio.run(coro)


def write_job(layout: VaultLayout, name: str, src: str) -> Path:
    """Write `src` as the job `name` in this vault's jobs directory.

    Five modules defined this, byte-identical. The jobs directory is created here
    because `install_bootstrap` does not make one: a vault with no jobs is the
    normal case, and `discover` treats an absent directory as empty.
    """
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    path = layout.jobs_dir / f"{name}.py"
    path.write_text(src, encoding="utf-8")
    return path


def structured(result: object) -> dict[str, Any]:
    """A tool call's `structured_content`, asserted present.

    FastMCP types it Optional because a tool may return unstructured text; every
    a2kay verb returns a model, so a `None` here is a verb that stopped doing that —
    a test failure worth reading, rather than the `NoneType is not subscriptable`
    the caller would otherwise get two lines later.
    """
    content = getattr(result, "structured_content", None)
    assert isinstance(content, dict), f"expected structured content, got {content!r}"
    return content


def one_row(conn: Any, sql: str, params: list[Any] | None = None) -> tuple[Any, ...]:
    """`conn.execute(...).fetchone()`, asserted present.

    A count query always returns a row, so `fetchone()`'s Optional is about the
    queries that do not — and a test that indexes it blind reports a TypeError
    instead of the query that came back empty.
    """
    row: tuple[Any, ...] | None = conn.execute(sql, params or []).fetchone()
    assert row is not None, f"query returned no row: {sql}"
    return row


def latest(router: EntityRouter, type_or_ref: str, id_: str | None = None) -> str:
    """The entity's current version — what an ``update`` must carry (update-merges-items).

    Takes a ``type/id`` ref, or the type and id apart.
    """
    ref = type_or_ref if id_ is None else f"{type_or_ref}/{id_}"
    return run(router.read(ref=ref)).meta.version


class FakeCtxBase:
    """The whole `JobCtx` surface, every method refusing. Override what your job uses.

    `JobCtx` is a Protocol over the surface both backends share, so a double must
    present that surface — not the three methods one job happens to call. Refusing
    rather than returning a default is the point: a job that starts calling `create`
    fails in the test that stands in for it, instead of silently getting `None`.
    """

    # Annotations, not properties: a subclass assigns these in `__init__`, and a
    # property with no setter would refuse that.
    graph: Any
    llm: Any

    def read(self, *, ref: str, section: str | None = None) -> Any:
        raise NotImplementedError

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> Any:
        raise NotImplementedError

    def create(self, **kwargs: Any) -> Any:
        raise NotImplementedError

    def update(self, **kwargs: Any) -> Any:
        raise NotImplementedError

    def delete(self, **kwargs: Any) -> Any:
        raise NotImplementedError

    def attachment(self, *, ref: str, name: str | None = None) -> Any:
        raise NotImplementedError

    def write_distilled(self, **kwargs: Any) -> Any:
        raise NotImplementedError

    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: Any = "hybrid", limit: int = 8) -> Any:
        raise NotImplementedError


def statements_field() -> FieldSpec:
    """`statements: list[statement]`, expanded the way a loaded ontology expands it.

    For tests that build an `EntityType` by hand rather than loading one: the test-only
    `statement` kind's fields and key come from its fixture definition, so a test never
    restates them.
    """
    store = OntologyStore(dir_=Path(__file__).parent / "fixture_kinds")
    store.load()
    statement = store.inline_kinds["statement"]
    return FieldSpec(name="statements", type="list[statement]", fields=statement.fields, item_key=statement.key)


def claim_uri(owner_uri: str, content: str) -> str:
    """The node uri of a statement with no `id`, on ``owner_uri``."""
    return inline_uri("statement", owner_uri, content)

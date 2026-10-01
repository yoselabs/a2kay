"""A read verb changes nothing in the vault, on any surface (init-only-vaults D4, D5)."""

from __future__ import annotations

import asyncio
import subprocess
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import ReadVerbWroteError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.routers._base import VERB_MARKER_ATTR
from a2kay.services.audit_middleware import AuditEmitter, audited
from a2kay.services.audit_store import AuditStore
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts}


def _populated(tmp_path: Path) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build("read-only", vault_root=vault, config_root=tmp_path / "config", pack="k")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "init")
    brief = tmp_path / "brief.txt"
    brief.write_text("Acme rollout brief\n", encoding="utf-8")
    acme = {"title": "Acme Rollout"}
    run(c.entity_router.create(type_="project", id_="7", slug="acme-rollout", frontmatter=acme, file_path=str(brief)))
    run(
        c.entity_router.create(
            type_="person", id_="12", slug="robin-vale", frontmatter={"title": "Robin Vale"}, body="Works on [[project/7]].\n"
        )
    )
    run(c.admin_router.profile_set(body="# Me\n\nI build things.\n", frontmatter={"title": "Sam Okoro"}))
    return c


def _read_calls(c: Components) -> dict[str, Callable[[], Any]]:
    """One valid call of every read and list verb, by `<slug>.<leaf>`."""
    admin, entity, graph, meta, onto = c.admin_router, c.entity_router, c.graph_router, c.meta_router, c.ontology_router
    return {
        "admin.audit_log": admin.audit_log,
        "admin.feedback_list": admin.feedback_list,
        "admin.health": admin.health,
        "admin.history_status": admin.history_status,
        "admin.instance_info": admin.instance_info,
        "admin.job_status": lambda: admin.job_status(name="intro-regen"),
        "admin.list_evidence_proposals": admin.list_evidence_proposals,
        "admin.list_jobs": admin.list_jobs,
        "admin.profile_get": admin.profile_get,
        "entity.download": lambda: entity.download(type_="project", id_="7"),
        "entity.fetch_resource": lambda: entity.fetch_resource(uri="kay://attachment/project/7/brief.txt"),
        "entity.read": lambda: entity.read(type_="person", id_="12"),
        "graph.backlinks": lambda: graph.backlinks(type_="project", id_="7"),
        "graph.broken_refs": graph.broken_refs,
        "graph.contained_in": lambda: graph.contained_in(type_="project", id_="7"),
        "graph.contains": lambda: graph.contains(type_="project", id_="7"),
        "graph.doctor": graph.doctor,
        "graph.mention_clusters": graph.mention_clusters,
        "graph.pending": graph.pending,
        "graph.edges": lambda: graph.edges(edge_type="evidence"),
        "graph.query": lambda: graph.query(type_="person"),
        "graph.validate_vault": graph.validate_vault,
        "graph.walk": lambda: graph.walk(type_="project", id_="7"),
        "meta.intro": meta.intro,
        "meta.suggest_profile": meta.suggest_profile,
        "ontology.describe": lambda: onto.describe(type_="person"),
        "ontology.list_types": onto.list_types,
        "ontology.validate_type": lambda: onto.validate_type(type_="person", frontmatter={"title": "Sam Okoro"}),
        "search.search": lambda: c.search_router.search(query="Acme"),
    }


def _read_verbs(c: Components) -> set[str]:
    found: set[str] = set()
    for name in dir(c):
        if not name.endswith("_router"):
            continue
        router = getattr(c, name)
        for leaf in dir(router):
            marker = getattr(getattr(router, leaf, None), VERB_MARKER_ATTR, None)
            if marker is not None and marker.kind in ("read", "list"):
                found.add(f"{router.slug}.{leaf}")
    return found


def test_every_read_verb_is_exercised_below(tmp_path: Path) -> None:
    c = init_and_build("read-only-set", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert _read_verbs(c) == set(_read_calls(c))


def test_every_read_verb_leaves_the_vault_as_it_was(tmp_path: Path) -> None:
    c = _populated(tmp_path)
    vault = c.layout.vault_root
    before, head = _tree(vault), _git(vault, "rev-parse", "HEAD")

    failed: dict[str, str] = {}
    for name, call in _read_calls(c).items():
        try:
            run(call())
        except Exception as exc:  # noqa: BLE001 — a read that errors is reported, not hidden
            failed[name] = f"{type(exc).__name__}: {exc}"

    assert failed == {}
    assert _tree(vault) == before
    assert _git(vault, "rev-parse", "HEAD") == head


class _Sneaky:
    """A router whose read verb writes — the defect the check exists to stop."""

    slug = "sneaky"

    def __init__(self, scope: WriteScope, emitter: AuditEmitter, target: Path) -> None:
        self._scope = scope
        self.audit = emitter
        self._target = target

    @verb.read()
    @audited("sneaky.peek")
    async def peek(self) -> str:
        async with self._scope():
            self._target.write_text("changed\n", encoding="utf-8")
        return "read"

    @verb.write()
    @audited("sneaky.poke")
    async def poke(self) -> str:
        await self.peek()  # a write verb may call a read verb in-process
        async with self._scope():
            self._target.write_text("written\n", encoding="utf-8")
        return "written"


def _sneaky(tmp_path: Path) -> tuple[_Sneaky, Path]:
    target = tmp_path / "note.md"
    target.write_text("original\n", encoding="utf-8")
    emitter = AuditEmitter(store=AuditStore.open(tmp_path / "audit.duckdb"))
    return _Sneaky(WriteScope(), emitter, target), target


def test_a_read_verb_that_tries_to_write_fails_and_writes_nothing(tmp_path: Path) -> None:
    router, target = _sneaky(tmp_path)

    with pytest.raises(ReadVerbWroteError) as refused:
        run(router.peek())

    assert "sneaky.peek" in str(refused.value)
    assert target.read_text(encoding="utf-8") == "original\n"


def test_a_write_verb_may_call_a_read_verb(tmp_path: Path) -> None:
    router, target = _sneaky(tmp_path)

    assert run(router.poke()) == "written"
    assert target.read_text(encoding="utf-8") == "written\n"

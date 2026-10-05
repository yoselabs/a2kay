"""Scenarios of the error catalogue (error-catalogue: self-correcting-errors,
optimistic-concurrency, entity-crud, validation-service).

Each test is one scenario from the change's delta specs: the refusal carries its code and
exactly the details the catalogue lists, and a refused write leaves the vault as it was.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.bootstrap.jobs import profile_regen
from a2kay.core.typed_errors import (
    AttachmentNameCollisionError,
    EntityUnreadableError,
    IdExistsError,
    IdRequiredError,
    NotFoundError,
    ServerOwnedKeyError,
    ValidationFailedError,
    VersionConflictError,
)
from a2kay.core.uri import ref as entity_ref
from a2kay.jobsdk.ctx import LoopbackCtx
from a2kay.services.jobs.spoke_client import SpokeClient
from a2kay.wire.models import Attach
from tests._helpers import run
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")


def _files(c: Components) -> list[str]:
    root = c.layout.vault_root
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".git" not in p.parts)


def _acme(c: Components) -> str:
    """Company stand-in: a project ``acme`` with a decision under it, read once; returns the
    version the agent holds."""
    run(c.entity_router.create(type_="project", id_="7", title="Acme", fields={"status": "open"}))
    run(c.entity_router.create(type_="project", id_="8", title="Fabrikam"))
    return run(c.entity_router.read(ref="project/7")).meta.version


def _someone_else_saves(c: Components) -> str:
    """Sam Okoro edits the same entity in between; returns the version that won."""
    held = run(c.entity_router.read(ref="project/7")).meta.version
    return run(c.entity_router.update(ref="project/7", version=held, fields={"status": "closed"})).version


# --- optimistic-concurrency: a conflict hands back what won ------------------------


@pytest.mark.parametrize("verb", ["update", "delete", "reparent"])
def test_a_stale_write_is_refused_with_the_current_entity(c: Components, verb: str) -> None:
    stale = _acme(c)
    won = _someone_else_saves(c)
    before = _files(c)
    attempts = {
        "update": lambda: c.entity_router.update(ref="project/7", version=stale, fields={"status": "paused"}),
        "delete": lambda: c.entity_router.delete(ref="project/7", version=stale),
        "reparent": lambda: c.entity_router.update(ref="project/7", version=stale, parent="project/8"),
    }

    with pytest.raises(VersionConflictError) as caught:
        run(attempts[verb]())

    assert caught.value.code == "version_conflict"
    assert caught.value.retryable is True
    details = caught.value.details
    assert set(details) == {"expected", "actual", "current"}
    assert details["expected"] == stale
    assert details["actual"] == won
    assert details["current"]["meta"]["version"] == won
    assert details["current"]["fields"]["status"] == "closed"
    assert _files(c) == before, "no conflict file, no side file, nothing moved or deleted"


def test_retrying_with_the_current_version_succeeds(c: Components) -> None:
    stale = _acme(c)
    _someone_else_saves(c)
    with pytest.raises(VersionConflictError) as caught:
        run(c.entity_router.update(ref="project/7", version=stale, fields={"status": "paused"}))

    current = caught.value.details["current"]
    run(c.entity_router.update(ref="project/7", version=current["meta"]["version"], fields={"status": "paused"}))

    assert run(c.entity_router.read(ref="project/7")).fields["status"] == "paused"


# --- self-correcting-errors: an unreadable file is a typed error -------------------

_BROKEN = {
    "unclosed_fence": "---\ntitle: Acme\nstatus: open\n",
    "not_a_mapping": "---\n- just\n- a list\n---\nbody\n",
    "merge_markers": "---\ntitle: Acme\n<<<<<<< HEAD\nstatus: open\n=======\nstatus: closed\n>>>>>>> theirs\n---\nbody\n",
}


@pytest.mark.parametrize("broken", sorted(_BROKEN))
def test_an_unparseable_file_is_entity_unreadable_and_left_alone(c: Components, broken: str) -> None:
    version = _acme(c)
    path = c.layout.vault_root / c.entity_store.locate(entity_ref("project", "7"))
    path.write_text(_BROKEN[broken], encoding="utf-8")
    bytes_before = path.read_bytes()

    for call in (
        lambda: c.entity_router.read(ref="project/7"),
        lambda: c.entity_router.update(ref="project/7", version=version, fields={"status": "closed"}),
    ):
        with pytest.raises(EntityUnreadableError) as caught:
            run(call())
        assert caught.value.code == "entity_unreadable"
        assert caught.value.details["ref"] == "project/7"
        assert caught.value.details["cause"]
        assert "\n" not in caught.value.details["cause"]

    assert path.read_bytes() == bytes_before


# --- validation-service: a blocked write lists every blocking finding ---------------


def test_two_blocking_findings_come_back_together(c: Components) -> None:
    before = _files(c)
    with pytest.raises(ValidationFailedError) as caught:
        run(c.entity_router.create(type_="project", id_="8", title="", fields={"mood": "cautious"}))

    assert caught.value.code == "validation_failed"
    findings = caught.value.details["findings"]
    assert {(f["check"], f["field"]) for f in findings} == {("required_field", "title"), ("undeclared_field", "mood")}
    assert all(f["reason"] for f in findings)
    assert _files(c) == before


# --- entity-crud: refusals told by their code --------------------------------------


def test_an_id_collision_names_the_existing_entity(c: Components) -> None:
    _acme(c)
    with pytest.raises(IdExistsError) as caught:
        run(c.entity_router.create(type_="project", id_="7", title="Other"))
    assert caught.value.code == "id_exists"
    assert caught.value.details == {"ref": "project/7"}


def test_a_slug_named_create_with_nothing_to_name_it_by(c: Components) -> None:
    with pytest.raises(IdRequiredError) as caught:
        run(c.entity_router.create(type_="note", title=" ", fields={"status": "draft"}))
    assert caught.value.details == {"type": "note"}


def test_a_server_owned_key_is_refused_by_its_code(c: Components) -> None:
    version = _acme(c)
    with pytest.raises(ServerOwnedKeyError) as caught:
        run(c.entity_router.update(ref="project/7", version=version, fields={"attachments": [{"name": "x"}]}))
    assert caught.value.code == "server_owned_key"
    assert caught.value.details == {"keys": ["attachments"]}


def test_an_attachment_name_differing_only_by_case_collides(c: Components, tmp_path: Path) -> None:
    _acme(c)
    for name in ("Deck.png", "deck.png"):
        drop = tmp_path / "drop" / name
        drop.parent.mkdir(exist_ok=True)
        drop.write_bytes(b"\x89PNG" + name.encode())
    version = run(c.entity_router.read(ref="project/7")).meta.version
    run(c.entity_router.update(ref="project/7", version=version, attach=Attach(local_file=str(tmp_path / "drop" / "Deck.png"))))
    version = run(c.entity_router.read(ref="project/7")).meta.version

    with pytest.raises(AttachmentNameCollisionError) as caught:
        run(c.entity_router.update(ref="project/7", version=version, attach=Attach(local_file=str(tmp_path / "drop" / "deck.png"))))

    assert caught.value.details == {"ref": "project/7", "name": "deck.png", "existing": "Deck.png"}


# --- a job receives the typed error a verb raised ----------------------------------


@pytest.mark.net
def test_a_job_over_the_spoke_catches_the_typed_errors(c: Components) -> None:
    token = c.leases.mint(scopes={"jobs"}, subject="job:catalogue")
    stale = _acme(c)
    _someone_else_saves(c)
    with contextlib.suppress(NotFoundError):  # a vault with no profile/me already
        run(c.entity_router.delete(ref="profile/me", force=True))

    def job(url: str) -> dict[str, Any]:
        spoke = SpokeClient(url, token)
        try:
            with pytest.raises(VersionConflictError) as caught:
                spoke.invoke("entity_update", ref="project/7", version=stale, fields={"status": "paused"})
            assert caught.value.details["current"]["fields"]["status"] == "closed"
            with pytest.raises(NotFoundError):
                spoke.invoke("entity_read", ref="project/404")
            # profile-regen's own `except NotFoundError` now matches over the spoke.
            return profile_regen.run(LoopbackCtx(spoke=spoke))
        finally:
            spoke.close()

    async def scenario() -> dict[str, Any]:
        async with serve_spoke(c) as url:
            return await asyncio.to_thread(job, url)

    assert asyncio.run(scenario()) == {"distilled": False, "reason": "no_kernel"}

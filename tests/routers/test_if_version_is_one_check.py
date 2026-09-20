"""A stale ``if_version`` answers the same way whichever verb was called.

``update`` delegated to ``core.version.write_with_precondition`` and raised
``VersionConflictError`` (kind ``policy``, retryable, conflict file written).
``delete`` and ``move`` hand-rolled the same check and raised ``ValidationError``
(kind ``input``, not retryable, no conflict file) — with a message saying
``version_mismatch`` while ``details["reason"]`` said ``version_conflict``.

Three live differences for one concept: the error kind on the wire envelope, the
``retryable`` flag a self-correcting client reads, and the error type it matches
on. `openspec/specs/optimistic-concurrency` and the foundation design both name
``move`` and ``delete`` as returning ``version_conflict``, so the hand-rolled
pair diverged from the written spec, not merely from each other.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

STALE = "sha256:0000000000000000000000000000000000000000000000000000000000000000"


def _setup(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="alpha", slug="alpha", frontmatter={"title": "Alpha"}))
    run(entity.create(type_="project", id_="beta", slug="beta", frontmatter={"title": "Beta"}))
    run(entity.create(type_="note", id_="n1", slug="n1", frontmatter={"title": "N1"}))
    return entity


def _verbs(entity: EntityRouter) -> dict[str, Callable[..., Any]]:
    return {
        "update": lambda **kw: entity.update(type_="note", id_="n1", body="new\n", **kw),
        "delete": lambda **kw: entity.delete(type_="note", id_="n1", **kw),
        "move": lambda **kw: entity.move(type_="artifact", id_="deck", new_parent="project/beta", **kw),
    }


@pytest.mark.parametrize("verb", ["update", "delete", "move"])
def test_a_stale_if_version_raises_one_error_type(tmp_path: Path, verb: str) -> None:
    entity = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", slug="deck", parent="project/alpha", frontmatter={"title": "Deck"}))

    with pytest.raises(VersionConflictError) as exc:
        run(_verbs(entity)[verb](if_version=STALE))

    assert exc.value.kind == "policy"
    assert exc.value.retryable is True
    assert exc.value.details["expected"] == STALE
    assert exc.value.details["actual"] != STALE


@pytest.mark.parametrize("verb", ["update", "delete", "move"])
def test_force_still_overrides_a_stale_if_version(tmp_path: Path, verb: str) -> None:
    entity = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", slug="deck", parent="project/alpha", frontmatter={"title": "Deck"}))

    run(_verbs(entity)[verb](if_version=STALE, force=True))


@pytest.mark.parametrize("verb", ["delete", "move"])
def test_a_matching_if_version_is_honoured(tmp_path: Path, verb: str) -> None:
    entity = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", slug="deck", parent="project/alpha", frontmatter={"title": "Deck"}))
    fresh = run(entity.read(type_="artifact", id_="deck")).version if verb == "move" else run(entity.read(type_="note", id_="n1")).version

    run(_verbs(entity)[verb](if_version=fresh))

"""Tests for the `conversation` kernel kind (ADR 0063; was `call`).

A conversation is people talking, kept as the occasion: it stands alone with no parent,
and the projects it names are references rather than children.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import children_of
from a2kay.core.typed_errors import A2KayError
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import run
from tests.conftest import Vault, build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter


TRANSCRIPT = "[00:00] me: morning\n\n[00:04] others: morning\n"


def _setup(tmp_path: Path, *, plugin: str = "numbered") -> tuple[EntityRouter, ValidationService, Vault]:
    v = build_vault(tmp_path, plugin=plugin)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    return entity, validation, v


# --- identity and path --------------------------------------------------------


def test_a_conversation_needs_no_parent_and_lands_under_its_month(tmp_path: Path) -> None:
    # The whole reason the kind stands alone: 315 of K's 586 calls name no project, so a kind
    # that required a parent could not hold them.
    entity, _, v = _setup(tmp_path)
    run(entity.create(type_="conversation", id_="2026-08-20_16-30-33Z", title="Intro call", body=TRANSCRIPT))
    assert (v.layout.vault_root / "Conversations" / "2026" / "08" / "2026-08-20_16-30-33Z.md").exists()


def test_the_same_recording_cannot_mint_a_second_entity(tmp_path: Path) -> None:
    # Identity is the instant, so a re-import resolves rather than duplicating.
    entity, _, _v = _setup(tmp_path)
    first = run(entity.create(type_="conversation", id_="2026-08-20_16-30-33Z", title="Intro call", body=TRANSCRIPT))
    # The same import again is a retry: it returns the first entity and writes nothing.
    again = run(entity.create(type_="conversation", id_="2026-08-20_16-30-33Z", title="Intro call", body=TRANSCRIPT))
    assert again.ref == first.ref
    assert again.changed is False
    # Different content for the same instant is refused.
    with pytest.raises(A2KayError) as exc:
        run(entity.create(type_="conversation", id_="2026-08-20_16-30-33Z", title="Another call", body=TRANSCRIPT))
    assert exc.value.code == "id_exists"


# --- the transcript is the content --------------------------------------------


def test_an_empty_transcript_is_reported(tmp_path: Path) -> None:
    _, validation, _v = _setup(tmp_path)
    result = validation.validate_entity(Entity(type="conversation", fields={"title": "Intro call"}, body=""))
    assert any(f.check == "body_policy" for f in (*result.warnings, *result.errors))


def test_a_transcript_satisfies_the_policy(tmp_path: Path) -> None:
    _, validation, _v = _setup(tmp_path)
    result = validation.validate_entity(Entity(type="conversation", fields={"title": "Intro call"}, body=TRANSCRIPT))
    assert not [f for f in (*result.warnings, *result.errors) if f.check == "body_policy"]


# --- the medium ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("medium", "refused"),
    [
        ("call", False),
        ("meeting", False),
        ("chat", False),
        ("email", False),
        # A dictation has no one else in it: an inbox item, never a conversation (ADR 0063).
        ("voice_note", True),
        ("Telegram", True),  # the product is the `channel`
    ],
)
def test_a_medium_is_one_of_four(tmp_path: Path, medium: str, refused: bool) -> None:
    _, validation, _v = _setup(tmp_path)
    result = validation.validate_entity(Entity(type="conversation", fields={"title": "Thread", "medium": medium}, body=TRANSCRIPT))
    assert any(f.check == "invalid_value" and f.field == "medium" for f in result.errors) is refused


# --- references are not children ----------------------------------------------


def test_nothing_is_a_child_of_a_conversation(tmp_path: Path) -> None:
    # A kind naming a parent is placement. A conversation refers to a project; it does not
    # contain one, so no kind may name `conversation` as a parent.
    _, _, v = _setup(tmp_path, plugin="kernel")
    assert children_of("conversation", v.ontology.schemas.values()) == []


def test_a_named_project_becomes_an_authored_edge(tmp_path: Path) -> None:
    entity, _, v = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(
        entity.create(
            type_="conversation",
            id_="2026-08-20_16-30-33Z",
            title="Intro call",
            fields={"projects": ["[[a2kay]]"]},
            body=TRANSCRIPT,
        ),
    )
    edges = [e for e in v.graph.outgoing("kay://entity/conversation/2026-08-20_16-30-33Z") if e.edge_type != "contained_in"]
    # `projects` is a declared link field (content-homes D1): the edge is named by it.
    assert [(e.edge_type, e.origin) for e in edges] == [("projects", "wikilink")]


# --- the plugin ------------------------------------------------------------------


def test_a_layered_plugin_inherits_conversation_from_the_kernel(tmp_path: Path) -> None:
    _, _, v = _setup(tmp_path)
    assert "conversation" in v.ontology.schemas


# --- the date prefix -----------------------------------------------------------


def test_a_date_only_id_still_threads_into_its_month(tmp_path: Path) -> None:
    # `journal` is identified by the date alone and must resolve exactly as before
    # the rule widened from a whole-id match to a prefix.
    entity, _, v = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(entity.create(type_="journal", parent="136", id_="2026-08-20", title="2026-08-20", body="Notes.\n"))
    assert (v.layout.vault_root / "Projects" / "136-a2kay" / "journal" / "2026" / "08" / "2026-08-20.md").exists()


def test_a_date_with_a_stray_digit_derives_nothing(tmp_path: Path) -> None:
    # `2026-08-201` is not a date, and must not read as one with a digit left over.
    entity, _, _v = _setup(tmp_path)
    # An id that is no instant is refused before it is placed, with what a conversation id is (a2kay-6x01.10).
    with pytest.raises(A2KayError, match="invalid_id") as exc:
        run(
            entity.create(
                type_="conversation", id_="2026-08-201", title="Not a date", fields={"started_at": "2026-08-20T10:00:00Z"}, body=TRANSCRIPT
            )
        )
    assert exc.value.code == "validation_failed"
    assert "YYYY-MM-DD_HH-MM-SSZ" in str(exc.value)

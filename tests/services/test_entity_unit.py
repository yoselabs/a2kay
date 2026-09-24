"""One named unit for the thing being validated, however it arrived.

a2kay carried three spellings of "an entity being validated": `validate_entity`
took a loose `(type, frontmatter, body)` triple, `validate_refs` took an
`Entity(uri, type, id, body)` with no frontmatter, and `frontmatter_io`
produced a `Document(frontmatter, body)` with no type. None of them was the
whole thing, and `resolve_pending` was handed an `Entity(type="")` — an
empty string standing in for "unknown", which is the absence spelling AGENTS.md
section 2 forbids.

`Entity` is the one unit. The MCP payload and the parsed file both become one.
"""

from __future__ import annotations

import pytest

from a2kay.core.schema import EntityType
from a2kay.services.validation import Entity, ValidationService


def _type(name: str = "note", **kw: object) -> EntityType:
    return EntityType(name=name, file_pattern="Notes/{slug}.md", **kw)  # type: ignore[arg-type]


# --- the unit ----------------------------------------------------------------


def test_an_entity_from_a_payload_needs_no_uri() -> None:
    # The create path validates BEFORE the first write, so there is no uri yet.
    e = Entity(type="note", frontmatter={"title": "X"}, body="hi")
    assert e.uri is None


def test_an_entity_defaults_to_empty_rather_than_absent() -> None:
    e = Entity(type="note")
    assert e.frontmatter == {}
    assert e.body == ""


def test_a_document_becomes_an_entity_by_naming_its_type() -> None:
    from a2kay.core.frontmatter_io import Document  # noqa: PLC0415

    doc = Document(frontmatter={"title": "X"}, body="hi")
    e = Entity.from_document("note", doc, uri="kay://entity/note/n1")
    assert (e.type, e.frontmatter, e.body, e.uri) == ("note", {"title": "X"}, "hi", "kay://entity/note/n1")


# --- both checks take it -----------------------------------------------------


def test_validate_entity_takes_the_unit() -> None:
    svc = ValidationService(schemas={"note": _type(body="expected")})
    result = svc.validate_entity(Entity(type="note", frontmatter={"title": "X"}, body=""))
    assert [f.check for f in result.warnings] == ["body_policy"]


def test_validate_refs_takes_the_same_unit() -> None:
    svc = ValidationService(schemas={"note": _type()}, ref_resolver=_NoResolver())
    entity = Entity(type="note", uri="kay://entity/note/n1", body="see [[nobody]]")
    assert [b.link_text for b in svc.validate_refs(entity)] == ["nobody"]


def test_validate_refs_refuses_an_entity_that_was_never_written() -> None:
    # A broken-ref finding names its source; an entity with no uri has no source.
    svc = ValidationService(schemas={"note": _type()}, ref_resolver=_NoResolver())
    with pytest.raises(ValueError, match="uri"):
        svc.validate_refs(Entity(type="note", body="see [[nobody]]"))


# --- the fake empty type is gone ---------------------------------------------


def test_resolve_pending_takes_the_two_things_it_reads() -> None:
    # It read `.id` and `.uri`; the type="" and body the caller filled in were noise.
    svc = ValidationService(schemas={}, ref_resolver=_NoResolver())
    assert svc.resolve_pending("some-name", "kay://entity/note/n1") == 0


def test_entity_ref_is_gone() -> None:
    import a2kay.services.validation as v  # noqa: PLC0415

    assert not hasattr(v, "EntityRef")


class _NoResolver:
    def resolve(self, link_text: str, source_type: str) -> tuple[None, list[tuple[str, float]]]:
        del link_text, source_type
        return None, []

    def list_pending_for(self, target_name_text: str) -> list[str]:
        del target_name_text
        return []

    def promote_pending(self, source_uri: str, link_text: str, target_uri: str) -> None:
        del source_uri, link_text, target_uri

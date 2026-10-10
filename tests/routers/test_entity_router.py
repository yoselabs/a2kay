"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _version(router: EntityRouter, ref: str) -> str:
    return run(router.read(ref=ref)).meta.version


def test_create_project_makes_folder_readme_and_timeline(vault: Vault) -> None:
    router, layout, ontology = vault.entity_router(), vault.layout, vault.ontology
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", title="Example"))
    vault = layout.vault_root
    assert (vault / "Projects" / "137-example" / "README.md").exists()
    assert (vault / "Projects" / "137-example" / "timeline.md").exists()
    assert out.ref == "project/137"
    assert len(out.version) == 64
    assert any(e.startswith("timeline/") for e in out.emitted)


def test_create_project_seeds_a_dated_timeline_entry(vault: Vault) -> None:
    """D9: the companion timeline is seeded with a dated log entry, not a bare stub."""
    router, layout, ontology = vault.entity_router(), vault.layout, vault.ontology
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", title="Example"))
    proj = run(router.read(ref="project/137"))
    timeline_text = (layout.vault_root / "Projects" / "137-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text  # no bare, undated stub
    assert proj.meta.created is not None
    created_date = proj.meta.created[:10]  # YYYY-MM-DD, robust to sub-second skew
    assert created_date in timeline_text
    assert out.ref == "project/137"


def test_create_research_seeds_a_dated_timeline_entry(vault: Vault) -> None:
    """D9 also covers `research` containers, not just `project`."""
    router, layout, ontology = vault.entity_router(), vault.layout, vault.ontology
    add_timeline_companion(ontology)
    run(router.create(type_="research", id_="159", title="Example"))
    research = run(router.read(ref="research/159"))
    timeline_text = (layout.vault_root / "Researches" / "159-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text
    assert research.meta.created is not None
    created_date = research.meta.created[:10]
    assert created_date in timeline_text


def test_create_rejects_a_title_passed_in_fields(vault: Vault) -> None:
    """`title` is its own argument; a `title` inside `fields` is a loud, immediate error
    rather than one of the two silently winning (mcp-wire-v2 entity-crud)."""
    router, layout, _ = vault.entity_router(), vault.layout, vault.ontology
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", title="Example", fields={"title": "Oops"}))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["argument"] == "fields"
    assert "title" in exc.value.details["value"]
    assert not (layout.vault_root / "Projects").exists()


def test_create_id_collision_fails(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="137", title="X"))
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", title="Y"))
    assert exc.value.code == "id_exists"


def test_update_preserves_untouched_keys(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="1", title="X", fields={"status": "open", "extra": {"owner": "Robin"}}))
    run(router.update(ref="project/1", version=_version(router, "project/1"), fields={"status": "closed"}))
    out = run(router.read(ref="project/1", section="*"))
    assert out.fields["status"] == "closed"
    assert out.title == "X"
    assert out.fields["extra"]["owner"] == "Robin"


def _is_iso_utc(v: object) -> bool:
    return isinstance(v, str) and "T" in v and v.endswith("Z")


def test_create_stamps_created_and_updated(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="note", id_="a", title="A"))
    meta = run(router.read(ref="note/a")).meta
    assert _is_iso_utc(meta.created)
    assert _is_iso_utc(meta.updated)


def test_update_bumps_updated_preserves_created(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="note", id_="a", title="A"))
    seeded = run(router.read(ref="note/a")).meta.created
    run(router.update(ref="note/a", version=_version(router, "note/a"), body="changed"))
    meta = run(router.read(ref="note/a")).meta
    assert meta.created == seeded
    assert _is_iso_utc(meta.updated)


def test_company_accepts_website_country_and_minimal(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    # Enrichment fields land without a validation error.
    run(
        router.create(
            type_="company",
            id_="78",
            title="Contoso",
            fields={"website": "https://www.contoso.example", "country": "Freedonia"},
        )
    )
    fields = run(router.read(ref="company/78")).fields
    assert fields["website"] == "https://www.contoso.example"
    assert fields["country"] == "Freedonia"
    # A minimal company (id/title/relationship only) also validates clean — no create error.
    run(router.create(type_="company", id_="85", title="Fabrikam", fields={"relationship": "client"}))


def test_delete_blocked_by_required_relation(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="decision", id_="1", parent="project/136", title="Foundation"))
    with pytest.raises(A2KayError) as exc:
        run(router.delete(ref="project/136"))
    assert exc.value.code == "referenced_required"
    assert exc.value.details["children"] == ["decision/1"]
    # Children are never orphaned: force does not delete a parent that holds them (r3 W3).
    with pytest.raises(A2KayError):
        run(router.delete(ref="project/136", force=True))


def test_force_delete_proceeds_over_links(vault: Vault) -> None:
    router, layout, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="project", id_="7", title="Other", body="Builds on [[project/136]]."))
    out = run(router.delete(ref="project/136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.ref == "project/136"
    assert out.dangling_referrers == ["project/7"]


def test_reparenting_is_id_preserving(vault: Vault) -> None:
    # ADR 0026/0030: reparenting relocates but never re-identifies. `update` has no id
    # parameter, and a reparent rewrites zero referrers (links are id-anchored, and the
    # id does not change). `move` is gone: reparenting is `update(parent=…)`.
    router, layout, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="project", id_="137", title="Zephyr"))
    run(router.create(type_="decision", id_="1", parent="project/136", title="Foundation"))
    run(router.create(type_="note", id_="n", title="N", body="See [[decision/1]].\n"))
    note_before = (layout.vault_root / "Notes" / "n.md").read_bytes()

    out = run(router.update(ref="decision/1", version=_version(router, "decision/1"), parent="project/137"))

    vault = layout.vault_root
    assert out.ref == "decision/1"
    assert not hasattr(out, "path")
    moved = run(router.read(ref="decision/1"))
    assert moved.id == "1"
    assert moved.ancestors[-1].ref == "project/137"
    assert list((vault / "Projects" / "137-zephyr").rglob("*foundation*.md"))
    assert not list((vault / "Projects" / "136-a2kay").rglob("*foundation*.md"))
    # No referrer was rewritten, and the inbound link still resolves.
    assert (vault / "Notes" / "n.md").read_bytes() == note_before
    assert ("note/n", "in") in [(r.ref, r.dir) for r in moved.links]


def test_update_cannot_change_an_id(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    run(router.create(type_="project", id_="136", title="a2kay"))
    version = _version(router, "project/136")
    # There is no id parameter on `update`: re-identifying an entity is not an update.
    with pytest.raises(TypeError):
        run(router.update(ref="project/136", version=version, id_="200"))  # type: ignore[unexpected-keyword] — the point: it is gone


def test_create_without_id_auto_mints_and_returns_it(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    for pid in ("139", "140", "141"):
        run(router.create(type_="project", id_=pid, title=f"P{pid}"))
    out = run(router.create(type_="project", title="New"))
    assert out.ref == "project/142"


def test_create_auto_mint_increments_on_second_call(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    first = run(router.create(type_="project", title="A"))
    second = run(router.create(type_="project", title="B"))
    assert int(second.ref.split("/")[1]) == int(first.ref.split("/")[1]) + 1


@pytest.mark.parametrize(
    ("type_", "id_", "title", "path", "ref"),
    [
        pytest.param("note", "idea", "Idea", "Notes/idea.md", "note/idea", id="slug-only-kind-is-not-auto-minted"),
        # source-and-decision-kinds: a citation lives top-level, not nested under a research.
        pytest.param("source", "17", "Pan & Yang 2024", "Sources/17-pan-yang-2024.md", "source/17", id="source-lands-top-level"),
    ],
)
def test_create_lands_where_the_kind_places_it(vault: Vault, type_: str, id_: str, title: str, path: str, ref: str) -> None:
    router, layout, _ = vault.entity_router(), vault.layout, vault.ontology
    out = run(router.create(type_=type_, id_=id_, title=title))
    assert (layout.vault_root / path).exists()
    assert out.ref == ref


def test_removed_verbs_are_gone(vault: Vault) -> None:
    router, _, _ = vault.entity_router(), vault.layout, vault.ontology
    assert not hasattr(router, "next_id")
    assert not hasattr(router, "exists")
    # lean-ontology: the kind-change `convert` verb is removed.
    assert not hasattr(router, "convert")
    # mcp-wire-v2: `move` is `update(parent=…)`; `download`/`fetch_resource` are `attachment`.
    assert not hasattr(router, "move")
    assert not hasattr(router, "download")
    assert not hasattr(router, "fetch_resource")


def test_create_source_missing_title_blocks(vault: Vault) -> None:
    """Missing required `title` is a block-severity `required_field` finding.

    Default flipped from warn to block 2026-08-31 (R186#C4): a kind that declares
    a field required now means it. Still reported through validate_entity rather
    than a raised A2KayError.
    """
    _, _, ontology = vault.entity_router(), vault.layout, vault.ontology
    validation = ValidationService(schemas=ontology)
    result = validation.validate_entity(Entity(type="source", id="18", body=""))
    checks = [w.check for w in result.warnings] + [e.check for e in result.errors]
    assert "required_field" in checks
    assert result.severity == "block"
    reasons = [e.reason for e in result.errors if e.check == "required_field"]
    assert any("title" in r for r in reasons)


def test_an_empty_id_mints_exactly_as_an_absent_one(tmp_path: Path, vault: Vault) -> None:
    """`id=""` and no id at all are the same request, and used to diverge.

    The mint guard was `minted_id is None`, so an empty string fell past it: nothing
    minted, `{id}` rendered as empty, and `Projects/{id}-{slug}/README.md` produced
    `Projects/-alpha/README.md` — a leading hyphen — while the URI carried `alpha`.
    Path and URI disagreed about the same entity.

    This needs the `k` pack specifically. Under the default `kernel` pack `project`
    is `Projects/{slug}/README.md`, which has no `{id}` to mint into, so both inputs
    look identical and the bug is invisible — which is how it survived one probe
    already.
    """
    router, layout, _ = vault.entity_router(), vault.layout, vault.ontology
    minted = run(router.create(type_="project", title="Alpha"))
    second = build_vault(tmp_path / "second")
    other, other_layout = second.entity_router(), second.layout
    empty = run(other.create(type_="project", id_="", title="Alpha"))

    assert empty.ref == minted.ref == "project/1"
    assert (layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert (other_layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert not list(other_layout.vault_root.glob("Projects/-*"))

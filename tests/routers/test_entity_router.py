"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError, IdRequiredError, NotFoundError, VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.ontology_store import OntologyStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, OntologyStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
    )
    return router, layout, ontology


def _version(router: EntityRouter, ref: str) -> str:
    return run(router.read(ref=ref)).meta.version


def test_create_project_makes_folder_readme_and_timeline(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", title="Example"))
    vault = layout.vault_root
    assert (vault / "Projects" / "137-example" / "README.md").exists()
    assert (vault / "Projects" / "137-example" / "timeline.md").exists()
    assert out.ref == "project/137"
    assert len(out.version) == 64
    assert any(e.startswith("timeline/") for e in out.emitted)


def test_create_project_seeds_a_dated_timeline_entry(tmp_path: Path) -> None:
    """D9: the companion timeline is seeded with a dated log entry, not a bare stub."""
    router, layout, ontology = _setup(tmp_path)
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


def test_create_research_seeds_a_dated_timeline_entry(tmp_path: Path) -> None:
    """D9 also covers `research` containers, not just `project`."""
    router, layout, ontology = _setup(tmp_path)
    add_timeline_companion(ontology)
    run(router.create(type_="research", id_="159", title="Example"))
    research = run(router.read(ref="research/159"))
    timeline_text = (layout.vault_root / "Researches" / "159-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text
    assert research.meta.created is not None
    created_date = research.meta.created[:10]
    assert created_date in timeline_text


def test_create_rejects_a_title_passed_in_fields(tmp_path: Path) -> None:
    """`title` is its own argument; a `title` inside `fields` is a loud, immediate error
    rather than one of the two silently winning (mcp-wire-v2 entity-crud)."""
    router, layout, _ = _setup(tmp_path)
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", title="Example", fields={"title": "Oops"}))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["argument"] == "fields"
    assert "title" in exc.value.details["value"]
    assert not (layout.vault_root / "Projects").exists()


def test_create_id_collision_fails(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="137", title="X"))
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", title="Y"))
    assert exc.value.code == "id_exists"


def test_read_returns_version_and_counts_children(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="decision", parent="project/136", title="Use DuckDB"))
    out = run(router.read(ref="project/136"))
    assert out.title == "a2kay"
    assert len(out.meta.version) == 64
    # The decision is contained_in the project → counted, not listed (05 §4.2).
    assert not any((row.ref or "").startswith("decision/") for row in out.links)
    assert out.link_counts == {"in:decision:contained_in": 1}


def test_read_lists_each_linked_entity_once(tmp_path: Path) -> None:
    """Containment plus a body mention are two edges and one link row each way."""
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    made = run(router.create(type_="decision", parent="project/136", title="Use DuckDB", body="For [[project/136]].\n"))
    target = run(router.read(ref="project/136"))
    source = run(router.read(ref=made.ref))
    assert [(r.ref, r.dir) for r in target.links].count((made.ref, "in")) == 1
    assert [(r.ref, r.dir) for r in source.links].count(("project/136", "out")) == 1
    assert source.ancestors[-1].ref == "project/136"


def test_read_missing_is_not_found(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        run(router.read(ref="project/nope"))


def test_update_preserves_untouched_keys(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", title="X", fields={"status": "open", "extra": {"owner": "Robin"}}))
    run(router.update(ref="project/1", version=_version(router, "project/1"), fields={"status": "closed"}))
    out = run(router.read(ref="project/1", section="*"))
    assert out.fields["status"] == "closed"
    assert out.title == "X"
    assert out.fields["extra"]["owner"] == "Robin"


def test_update_with_matching_if_version_succeeds(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", title="X"))
    read = run(router.read(ref="project/1"))
    out = run(router.update(ref="project/1", fields={"status": "done"}, version=read.meta.version))
    assert out.version != read.meta.version


def _is_iso_utc(v: object) -> bool:
    return isinstance(v, str) and "T" in v and v.endswith("Z")


def test_create_stamps_created_and_updated(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="note", id_="a", title="A"))
    meta = run(router.read(ref="note/a")).meta
    assert _is_iso_utc(meta.created)
    assert _is_iso_utc(meta.updated)


def test_create_respects_incoming_created(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    seeded = "2026-04-23T00:00:00Z"
    run(router.create(type_="company", id_="85", title="Fabrikam", created=seeded))
    meta = run(router.read(ref="company/85")).meta
    assert meta.created == seeded  # migration provenance preserved
    assert meta.updated != seeded  # updated is "now", not the incoming value
    assert _is_iso_utc(meta.updated)


def test_update_bumps_updated_preserves_created(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    seeded = "2026-04-23T00:00:00Z"
    run(router.create(type_="note", id_="a", title="A", created=seeded))
    run(router.update(ref="note/a", version=_version(router, "note/a"), body="changed"))
    meta = run(router.read(ref="note/a")).meta
    assert meta.created == seeded
    assert _is_iso_utc(meta.updated)


def test_company_accepts_website_country_and_minimal(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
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
    # A minimal company (id/title/tags only) also validates clean — no create error.
    run(router.create(type_="company", id_="85", title="Fabrikam", fields={"tags": ["client"]}))


def test_update_with_stale_if_version_conflicts(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", title="X"))
    with pytest.raises(VersionConflictError):
        run(router.update(ref="project/1", fields={"status": "done"}, version="deadbeef" * 8))


def test_delete_blocked_by_required_relation(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="decision", id_="1", parent="project/136", title="Foundation"))
    with pytest.raises(A2KayError) as exc:
        run(router.delete(ref="project/136"))
    assert exc.value.code == "referenced_required"
    assert exc.value.details["referrers"] == ["decision/1"]


def test_force_delete_proceeds(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    run(router.create(type_="decision", id_="1", parent="project/136", title="F"))
    out = run(router.delete(ref="project/136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.ref == "project/136"
    assert out.dangling_referrers == ["decision/1"]


def test_reparenting_is_id_preserving(tmp_path: Path) -> None:
    # ADR 0026/0030: reparenting relocates but never re-identifies. `update` has no id
    # parameter, and a reparent rewrites zero referrers (links are id-anchored, and the
    # id does not change). `move` is gone: reparenting is `update(parent=…)`.
    router, layout, _ = _setup(tmp_path)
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


def test_update_cannot_change_an_id(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    version = _version(router, "project/136")
    # There is no id parameter on `update`: re-identifying an entity is not an update.
    with pytest.raises(TypeError):
        run(router.update(ref="project/136", version=version, id_="200"))  # type: ignore[unexpected-keyword] — the point: it is gone


def test_create_without_id_auto_mints_and_returns_it(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for pid in ("139", "140", "141"):
        run(router.create(type_="project", id_=pid, title=f"P{pid}"))
    out = run(router.create(type_="project", title="New"))
    assert out.ref == "project/142"


def test_create_auto_mint_increments_on_second_call(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    first = run(router.create(type_="project", title="A"))
    second = run(router.create(type_="project", title="B"))
    assert int(second.ref.split("/")[1]) == int(first.ref.split("/")[1]) + 1


def test_create_slug_only_kind_is_not_auto_minted(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    out = run(router.create(type_="note", id_="idea", title="Idea"))
    assert (layout.vault_root / "Notes" / "idea.md").exists()
    assert out.ref == "note/idea"


def test_a_slug_named_create_with_only_a_title_takes_its_id_from_the_title(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    created = run(router.create(type_="note", title="No slug"))
    assert created.ref == "note/no-slug"


def test_a_slug_named_create_with_nothing_to_name_it_by_is_refused(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(IdRequiredError, match="id_required"):
        run(router.create(type_="note", title=" ", fields={"status": "draft"}))


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    assert not hasattr(router, "next_id")
    assert not hasattr(router, "exists")
    # lean-ontology: the kind-change `convert` verb is removed.
    assert not hasattr(router, "convert")
    # mcp-wire-v2: `move` is `update(parent=…)`; `download`/`fetch_resource` are `attachment`.
    assert not hasattr(router, "move")
    assert not hasattr(router, "download")
    assert not hasattr(router, "fetch_resource")


def test_create_source_lands_top_level(tmp_path: Path) -> None:
    """source-and-decision-kinds: a citation lives top-level, not nested under a research."""
    router, layout, _ = _setup(tmp_path)
    out = run(router.create(type_="source", id_="17", title="Pan & Yang 2024"))
    assert (layout.vault_root / "Sources" / "17-pan-yang-2024.md").exists()
    assert out.ref == "source/17"


def test_create_source_missing_title_blocks(tmp_path: Path) -> None:
    """Missing required `title` is a block-severity `required_field` finding.

    Default flipped from warn to block 2026-08-31 (R186#C4): a kind that declares
    a field required now means it. Still reported through validate_entity rather
    than a raised A2KayError.
    """
    _, _, ontology = _setup(tmp_path)
    validation = ValidationService(schemas=ontology)
    result = validation.validate_entity(Entity(type="source", id="18", body=""))
    checks = [w.check for w in result.warnings] + [e.check for e in result.errors]
    assert "required_field" in checks
    assert result.severity == "block"
    reasons = [e.reason for e in result.errors if e.check == "required_field"]
    assert any("title" in r for r in reasons)


def test_an_empty_id_mints_exactly_as_an_absent_one(tmp_path: Path) -> None:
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
    router, layout, _ = _setup(tmp_path)
    minted = run(router.create(type_="project", title="Alpha"))
    other, other_layout, _ = _setup(tmp_path / "second")
    empty = run(other.create(type_="project", id_="", title="Alpha"))

    assert empty.ref == minted.ref == "project/1"
    assert (layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert (other_layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert not list(other_layout.vault_root.glob("Projects/-*"))

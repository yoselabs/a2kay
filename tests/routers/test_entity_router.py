"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError, IdRequiredError, NotFoundError, VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import latest, run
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


def test_create_project_makes_folder_readme_and_timeline(tmp_path: Path) -> None:
    router, layout, ontology = _setup(tmp_path)
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", slug="example", frontmatter={"title": "Example"}))
    vault = layout.vault_root
    assert (vault / "Projects" / "137-example" / "README.md").exists()
    assert (vault / "Projects" / "137-example" / "timeline.md").exists()
    assert out.uri == "kay://entity/project/137"
    assert len(out.version) == 64
    assert any("timeline.md" in e for e in out.emitted)


def test_create_project_seeds_a_dated_timeline_entry(tmp_path: Path) -> None:
    """D9: the companion timeline is seeded with a dated log entry, not a bare stub."""
    router, layout, ontology = _setup(tmp_path)
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", slug="example", frontmatter={"title": "Example"}))
    proj = run(router.read(type_="project", id_="137"))
    timeline_text = (layout.vault_root / "Projects" / "137-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text  # no bare, undated stub
    created_date = proj.frontmatter["created"][:10]  # YYYY-MM-DD, robust to sub-second skew
    assert created_date in timeline_text
    assert out.uri == "kay://entity/project/137"


def test_create_research_seeds_a_dated_timeline_entry(tmp_path: Path) -> None:
    """D9 also covers `research` containers, not just `project`."""
    router, layout, ontology = _setup(tmp_path)
    add_timeline_companion(ontology)
    run(router.create(type_="research", id_="159", slug="example", frontmatter={"title": "Example"}))
    research = run(router.read(type_="research", id_="159"))
    timeline_text = (layout.vault_root / "Researches" / "159-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text
    created_date = research.frontmatter["created"][:10]
    assert created_date in timeline_text


def test_create_rejects_content_fields_passed_via_args(tmp_path: Path) -> None:
    """args fills file_pattern placeholders only; content belongs in frontmatter.
    Silently accepting a misplaced ``title``/``status`` in args would write a
    corrupted document with the template's literal placeholder — this must be a
    loud, immediate error instead."""
    router, _, _ = _setup(tmp_path)
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", slug="example", args={"title": "Oops"}))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["argument"] == "args"
    assert "title" in exc.value.details["value"]


def test_create_id_collision_fails(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="137", slug="example", frontmatter={"title": "X"}))
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", slug="other", frontmatter={"title": "Y"}))
    assert exc.value.code == "id_exists"


def test_read_returns_version_and_backlinks(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.create(type_="decision", parent="project/136", frontmatter={"title": "Use DuckDB"}))
    out = run(router.read(type_="project", id_="136"))
    assert out.frontmatter["title"] == "a2kay"
    assert len(out.version) == 64
    # The decision is contained_in the project → counted, not listed (05 §4.2).
    assert not any("decision" in b for b in out.backlinks)
    assert out.link_counts == {"in:decision:contained_in": 1}


def test_read_lists_each_linked_entity_once(tmp_path: Path) -> None:
    """Containment plus a body mention are two edges and one backlink (and one outgoing)."""
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    made = run(router.create(type_="decision", parent="project/136", frontmatter={"title": "Use DuckDB"}, body="For [[project/136]].\n"))
    decision_id = made.uri.rsplit("/", 1)[-1]
    target = run(router.read(type_="project", id_="136"))
    source = run(router.read(type_="decision", id_=decision_id))
    assert target.backlinks.count(made.uri) == 1
    assert source.outgoing.count("kay://entity/project/136") == 1


def test_read_missing_is_not_found(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        run(router.read(type_="project", id_="nope"))


def test_update_preserves_untouched_keys(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", slug="p", frontmatter={"title": "X", "status": "open", "extra": {"owner": "Robin"}}))
    run(router.update(type_="project", id_="1", version=latest(router, "project", "1"), frontmatter={"status": "closed"}))
    out = run(router.read(type_="project", id_="1"))
    assert out.frontmatter["status"] == "closed"
    assert out.frontmatter["title"] == "X"
    assert out.frontmatter["extra"]["owner"] == "Robin"


def test_update_with_matching_if_version_succeeds(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", slug="p", frontmatter={"title": "X"}))
    read = run(router.read(type_="project", id_="1"))
    out = run(router.update(type_="project", id_="1", frontmatter={"status": "done"}, version=read.version))
    assert out.version != read.version


def _is_iso_utc(v: object) -> bool:
    return isinstance(v, str) and "T" in v and v.endswith("Z")


def test_create_stamps_created_and_updated(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="note", slug="a", frontmatter={"title": "A"}))
    fm = run(router.read(type_="note", id_="a")).frontmatter
    assert _is_iso_utc(fm["created"])
    assert _is_iso_utc(fm["updated"])


def test_create_respects_incoming_created(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    seeded = "2026-04-23T00:00:00Z"
    run(router.create(type_="company", id_="85", slug="fabrikam", frontmatter={"title": "Fabrikam", "created": seeded}))
    fm = run(router.read(type_="company", id_="85")).frontmatter
    assert fm["created"] == seeded  # migration provenance preserved
    assert fm["updated"] != seeded  # updated is "now", not the incoming value
    assert _is_iso_utc(fm["updated"])


def test_update_bumps_updated_preserves_created(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    seeded = "2026-04-23T00:00:00Z"
    run(router.create(type_="note", slug="a", frontmatter={"title": "A", "created": seeded}))
    run(router.update(type_="note", id_="a", version=latest(router, "note", "a"), body="changed"))
    fm = run(router.read(type_="note", id_="a")).frontmatter
    assert fm["created"] == seeded
    assert _is_iso_utc(fm["updated"])


def test_company_accepts_website_country_and_minimal(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    # Enrichment fields land without a validation error.
    run(
        router.create(
            type_="company",
            id_="78",
            slug="contoso",
            frontmatter={"title": "Contoso", "website": "https://www.contoso.example", "country": "Freedonia"},
        )
    )
    fm = run(router.read(type_="company", id_="78")).frontmatter
    assert fm["website"] == "https://www.contoso.example"
    assert fm["country"] == "Freedonia"
    # A minimal company (id/title/tags only) also validates clean — no create error.
    run(router.create(type_="company", id_="85", slug="fabrikam", frontmatter={"title": "Fabrikam", "tags": ["client"]}))


def test_update_with_stale_if_version_conflicts(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="1", slug="p", frontmatter={"title": "X"}))
    with pytest.raises(VersionConflictError):
        run(router.update(type_="project", id_="1", frontmatter={"status": "done"}, version="deadbeef" * 8))


def test_delete_blocked_by_required_relation(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.create(type_="decision", id_="0001", slug="foundation", parent="136", frontmatter={"title": "Foundation", "parent": "136"}))
    with pytest.raises(A2KayError) as exc:
        run(router.delete(type_="project", id_="136"))
    assert exc.value.code == "referenced_required"


def test_force_delete_proceeds(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.create(type_="decision", id_="0001", slug="foundation", parent="136", frontmatter={"title": "F", "parent": "136"}))
    run(router.delete(type_="project", id_="136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()


def test_move_is_id_preserving(tmp_path: Path) -> None:
    # ADR 0026/0030: move relocates but never re-identifies. There is no `new_id`
    # parameter, and a move rewrites zero referrers (links are id-anchored, and the
    # id does not change). This replaces the old id-changing move + referrer rewrite.
    router, layout, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.create(type_="decision", id_="0001", slug="foundation", parent="136", frontmatter={"title": "F"}))

    out = run(router.move(type_="project", id_="136"))

    vault = layout.vault_root
    # Identity + location preserved; the entity is still addressable by the same id.
    assert (vault / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.uri == "kay://entity/project/136"
    assert run(router.read(type_="project", id_="136")).id == "136"
    # MoveResult no longer carries referrer rewrites (the field is removed).
    assert not hasattr(out, "referrers_updated")


def test_move_rejects_id_change(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # The `new_id` parameter is gone: re-identifying an entity is not a move.
    with pytest.raises(TypeError):
        run(router.move(type_="project", id_="136", new_id="200"))  # type: ignore[unexpected-keyword] — the point: it is gone


def test_create_without_id_auto_mints_and_returns_it(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    for pid in ("139", "140", "141"):
        run(router.create(type_="project", id_=pid, slug="p", frontmatter={"title": "P"}))
    out = run(router.create(type_="project", slug="new-thing", frontmatter={"title": "New"}))
    assert out.id == "142"
    assert out.uri == "kay://entity/project/142"


def test_create_auto_mint_increments_on_second_call(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    first = run(router.create(type_="project", slug="a", frontmatter={"title": "A"}))
    second = run(router.create(type_="project", slug="b", frontmatter={"title": "B"}))
    assert int(second.id) == int(first.id) + 1


def test_create_slug_only_kind_is_not_auto_minted(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    out = run(router.create(type_="note", slug="idea", frontmatter={"title": "Idea"}))
    assert (layout.vault_root / "Notes" / "idea.md").exists()
    assert out.id == "idea"


def test_a_slug_named_create_with_only_a_title_takes_its_id_from_the_title(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    created = run(router.create(type_="note", frontmatter={"title": "No slug"}))
    assert created.id == "no-slug"


def test_a_slug_named_create_with_nothing_to_name_it_by_is_refused(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    with pytest.raises(IdRequiredError, match="id_required"):
        run(router.create(type_="note", frontmatter={"status": "draft"}))


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    router, _, _ = _setup(tmp_path)
    assert not hasattr(router, "next_id")
    assert not hasattr(router, "exists")
    # lean-ontology: the kind-change `convert` verb is removed.
    assert not hasattr(router, "convert")


def test_create_source_lands_top_level(tmp_path: Path) -> None:
    """source-and-decision-kinds: a citation lives top-level, not nested under a research."""
    router, layout, _ = _setup(tmp_path)
    out = run(router.create(type_="source", id_="17", slug="pan-yang-2024", frontmatter={"title": "Pan & Yang 2024"}))
    assert (layout.vault_root / "Sources" / "17-pan-yang-2024.md").exists()
    assert out.uri == "kay://entity/source/17"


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
    router, _, _ = _setup(tmp_path)
    minted = run(router.create(type_="project", frontmatter={"title": "Alpha"}))
    other, _, _ = _setup(tmp_path / "second")
    empty = run(other.create(type_="project", id_="", frontmatter={"title": "Alpha"}))

    assert (empty.uri, empty.path) == (minted.uri, minted.path)
    assert empty.path == "Projects/001-alpha/README.md"

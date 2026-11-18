"""Tests for EntityRouter — the single write path (entity-crud spec)."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from a2kay.core.call_context import Call, entered
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, TrustRaiseError
from a2kay.services.validation import Entity, ValidationService
from a2kay.wire.models import CreateResult
from tests._helpers import decider, latest, run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import ActionReview
    from tests.conftest import Vault


@pytest.mark.parametrize("principal", ["job", "job:fixture-review"])
@pytest.mark.parametrize("operation", ["review", "update"])
def test_jobs_cannot_review_actions(vault: Vault, principal: str, operation: str) -> None:
    router = vault.entity_router()
    decision = {"line_key": "4c6ba9044bef", "decision": "confirmed"}
    with entered(Call(principal=principal)), pytest.raises(InvalidArgumentError, match="jobs cannot review"):
        if operation == "review":
            run(router.review(ref="conversation/missing", version="unused", line_key="4c6ba9044bef", decision="confirmed"))
        else:
            # The job ctx forwards JSON arguments without the MCP adapter's coercion.
            run(router.update(ref="conversation/missing", version="unused", review=cast("ActionReview", decision)))


def test_create_project_makes_folder_readme_and_timeline(vault: Vault) -> None:
    router, layout, ontology = vault.entity_router(), vault.layout, vault.ontology
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", title="Example", body="Notes.\n"))
    root = layout.vault_root
    assert (root / "Projects" / "137-example" / "README.md").exists()
    assert (root / "Projects" / "137-example" / "timeline.md").exists()
    assert out.ref == "project/137"
    assert len(out.version) == 8
    assert any(e.startswith("timeline/") for e in out.emitted)


def test_create_project_seeds_a_dated_timeline_entry(vault: Vault) -> None:
    """D9: the companion timeline is seeded with a dated log entry, not a bare stub."""
    router, layout, ontology = vault.entity_router(), vault.layout, vault.ontology
    add_timeline_companion(ontology)
    out = run(router.create(type_="project", id_="137", title="Example", body="Notes.\n"))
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
    run(router.create(type_="research", id_="159", title="Example", body="Notes.\n"))
    research = run(router.read(ref="research/159"))
    timeline_text = (layout.vault_root / "Researches" / "159-example" / "timeline.md").read_text(encoding="utf-8")
    assert "{{ created }}" not in timeline_text
    assert "- Created." not in timeline_text
    assert research.meta.created is not None
    created_date = research.meta.created[:10]
    assert created_date in timeline_text


def test_create_takes_a_title_inside_fields_and_refuses_two_that_differ(vault: Vault) -> None:
    """`title` beside `fields` or inside them is one thing; sent twice and different, neither silently wins."""
    router = vault.entity_router()
    run(router.create(type_="project", id_="137", fields={"title": "Example"}, body="Notes.\n"))
    assert run(router.read(ref="project/137")).title == "Example"
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="138", title="Example", fields={"title": "Oops"}, body="Notes.\n"))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["argument"] == "title"


def test_create_id_collision_fails(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="137", title="X", body="Notes.\n"))
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="137", title="Y", body="Notes.\n"))
    assert exc.value.code == "id_exists"


def test_update_preserves_untouched_keys(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="1", title="X", fields={"status": "open", "extra": {"owner": "Robin"}}, body="Notes.\n"))
    run(router.update(ref="project/1", version=latest(router, "project/1"), fields={"status": "closed"}))
    out = run(router.read(ref="project/1", section="*"))
    assert out.fields["status"] == "closed"
    assert out.title == "X"
    assert out.fields["extra"]["owner"] == "Robin"


def _is_iso_utc(v: object) -> bool:
    return isinstance(v, str) and "T" in v and v.endswith("Z")


def test_create_stamps_created_and_updated(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="note", id_="a", title="A"))
    meta = run(router.read(ref="note/a")).meta
    assert _is_iso_utc(meta.created)
    assert _is_iso_utc(meta.updated)


def test_update_bumps_updated_preserves_created(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="note", id_="a", title="A"))
    seeded = run(router.read(ref="note/a")).meta.created
    run(router.update(ref="note/a", version=latest(router, "note/a"), body="changed"))
    meta = run(router.read(ref="note/a")).meta
    assert meta.created == seeded
    assert _is_iso_utc(meta.updated)


def test_org_accepts_website_country_and_minimal(vault: Vault) -> None:
    router = vault.entity_router()
    # Enrichment fields land without a validation error.
    run(
        router.create(
            type_="org",
            id_="78",
            title="Contoso",
            fields={"website": "https://www.contoso.example", "country": "Freedonia"},
        )
    )
    fields = run(router.read(ref="org/78")).fields
    assert fields["website"] == "https://www.contoso.example"
    assert fields["country"] == "Freedonia"
    # A minimal org (id/title/relationship only) also validates clean — no create error.
    run(router.create(type_="org", id_="85", title="Fabrikam", fields={"relationship_type": "client"}))


def test_delete_blocked_by_required_relation(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(router.create(type_="decision", fields=decider(router), id_="1", parent="project/136", title="Foundation", body="Notes.\n"))
    with pytest.raises(A2KayError) as exc:
        run(router.delete(ref="project/136"))
    assert exc.value.code == "referenced_required"
    assert exc.value.details["children"] == ["decision/1"]
    # Children are never orphaned: force does not delete a parent that holds them (r3 W3).
    with pytest.raises(A2KayError):
        run(router.delete(ref="project/136", force=True))


def test_force_delete_proceeds_over_links(vault: Vault) -> None:
    router, layout = vault.entity_router(), vault.layout
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(router.create(type_="project", id_="7", title="Other", body="Builds on [[project/136]]."))
    out = run(router.delete(ref="project/136", force=True))
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "README.md").exists()
    assert out.ref == "project/136"
    assert out.dangling_referrers == ["project/7"]


def test_reparenting_is_id_preserving(vault: Vault) -> None:
    # ADR 0026/0030: reparenting relocates but never re-identifies. `update` has no id
    # parameter, and a reparent rewrites zero referrers (links are id-anchored, and the
    # id does not change). `move` is gone: reparenting is `update(parent=…)`.
    router, layout = vault.entity_router(), vault.layout
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(router.create(type_="project", id_="137", title="Zephyr", body="Notes.\n"))
    run(router.create(type_="decision", fields=decider(router), id_="1", parent="project/136", title="Foundation", body="Notes.\n"))
    run(router.create(type_="note", id_="n", title="N", body="See [[decision/1]].\n"))
    note_before = (layout.vault_root / "Notes" / "n.md").read_bytes()

    out = run(router.update(ref="decision/1", version=latest(router, "decision/1"), parent="project/137"))

    root = layout.vault_root
    assert out.ref == "decision/1"
    assert not hasattr(out, "path")
    moved = run(router.read(ref="decision/1"))
    assert moved.id == "1"
    assert moved.ancestors[-1].ref == "project/137"
    assert list((root / "Projects" / "137-zephyr").rglob("*foundation*.md"))
    assert not list((root / "Projects" / "136-a2kay").rglob("*foundation*.md"))
    # No referrer was rewritten, and the inbound link still resolves.
    assert (root / "Notes" / "n.md").read_bytes() == note_before
    assert ("note/n", "in") in [(r.ref, r.dir) for r in moved.links]


def test_update_cannot_change_an_id(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    version = latest(router, "project/136")
    # There is no id parameter on `update`: re-identifying an entity is not an update.
    with pytest.raises(TypeError):
        run(router.update(ref="project/136", version=version, id_="200"))  # type: ignore[unexpected-keyword] — the point: it is gone


def test_create_without_id_auto_mints_and_returns_it(vault: Vault) -> None:
    router = vault.entity_router()
    for pid in ("139", "140", "141"):
        run(router.create(type_="project", id_=pid, title=f"P{pid}", body="Notes.\n"))
    out = run(router.create(type_="project", title="New", body="Notes.\n"))
    assert out.ref == "project/142"


def test_create_auto_mint_increments_on_second_call(vault: Vault) -> None:
    router = vault.entity_router()
    first = run(router.create(type_="project", title="A", body="Notes.\n"))
    second = run(router.create(type_="project", title="B", body="Notes.\n"))
    assert int(second.ref.split("/")[1]) == int(first.ref.split("/")[1]) + 1


@pytest.mark.parametrize(
    ("type_", "id_", "title", "path", "ref"),
    [
        pytest.param("note", "idea", "Idea", "Notes/idea.md", "note/idea", id="slug-only-kind-is-not-auto-minted"),
        # source-and-decision-kinds: a citation lives top-level, not nested under a research.
        pytest.param("source", "17", "Pan & Yang 2024", "Sources/17-pan-yang-2024.md", "source/17", id="source-lands-top-level"),
    ],
)
def test_create_lands_where_the_kind_places_it(vault: Vault, *, type_: str, id_: str, title: str, path: str, ref: str) -> None:
    router, layout = vault.entity_router(), vault.layout
    out = run(router.create(type_=type_, id_=id_, title=title))
    assert (layout.vault_root / path).exists()
    assert out.ref == ref


def test_removed_verbs_are_gone(vault: Vault) -> None:
    router = vault.entity_router()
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
    ontology = vault.ontology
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

    This needs the numbered test plugin specifically. Under the default `kernel` plugin `project`
    is `Projects/{slug}/README.md`, which has no `{id}` to mint into, so both inputs
    look identical and the bug is invisible — which is how it survived one probe
    already.
    """
    router, layout = vault.entity_router(), vault.layout
    minted = run(router.create(type_="project", title="Alpha", body="Notes.\n"))
    second = build_vault(tmp_path / "second")
    other, other_layout = second.entity_router(), second.layout
    empty = run(other.create(type_="project", id_="", title="Alpha", body="Notes.\n"))

    assert empty.ref == minted.ref == "project/1"
    assert (layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert (other_layout.vault_root / "Projects" / "001-alpha" / "README.md").exists()
    assert not list(other_layout.vault_root.glob("Projects/-*"))


def test_a_warning_the_write_earned_comes_back_in_the_result(vault: Vault) -> None:
    """ADR 0052: nothing is dropped between the validator and the result. A kind that turns a rule
    down to a warning still tells the writer, on create and on update."""
    note = vault.ontology.get("note")
    vault.ontology.upsert(note.model_copy(update={"body": "expected", "validation_overrides": {"body_policy": "warn"}}))
    router = vault.entity_router()

    made = run(router.create(type_="note", title="Tide log"))
    assert any(w.startswith("body_policy: body: note content belongs in the body") for w in made.warnings)

    version = run(router.read(ref=made.ref, section="*")).meta.version
    changed = run(router.update(ref=made.ref, version=version, title="Tide log, east berth"))
    assert any(w.startswith("body_policy:") for w in changed.warnings)


def test_a_low_trust_mark_is_set_by_anyone_and_removed_only_by_the_owner(vault: Vault) -> None:
    """An agent may mark a record low-trust; taking the mark off is the owner's (no call context = the owner's CLI)."""
    router = vault.entity_router()
    made = run(router.create(type_="inbox", title="Imported page", fields={"trust": "low"}))
    own = run(router.create(type_="inbox", title="Own notes"))
    assert run(router.read(ref=made.ref)).fields["trust"] == "low"
    with entered(Call(principal="mcp")):
        assert run(router.update(ref=own.ref, version=own.version, fields={"trust": "low"})).changed
        with pytest.raises(TrustRaiseError):
            run(router.update(ref=made.ref, version=made.version, fields={"trust": None}))
    run(router.update(ref=made.ref, version=made.version, fields={"trust": None}))
    assert "trust" not in run(router.read(ref=made.ref)).fields


def _web_calls(vault: Vault, base: str | None) -> dict[str, dict[str, object]]:
    """The wire form of each write shape, called as a caller whose request reached the server by ``base``."""
    router = vault.entity_router()
    with entered(Call(principal="mcp:claude", web_base=base)):
        made = run(router.create(type_="person", id_="3", title="Robin Vale"))
        batch = run(
            router.create(
                items=[
                    {"type": "person", "id": "4", "title": "Max Rowe"},
                    {"type": "person", "title": "Ida Cole"},
                    {"type": "nosuch", "title": "Refused"},
                ]
            )
        )
        first = batch.results[0]
        assert isinstance(first, CreateResult)
        update = run(router.update(ref="person/3", version=made.version, title="Robin Vale Jr"))
        sweep = run(router.update(items=[{"ref": "person/4", "version": first.version, "title": "Max Rowe Jr"}]))
        read = run(router.read(ref="person/3"))
    shapes = {"create": made, "batch": batch, "update": update, "sweep": sweep, "read": read}
    return {name: out.model_dump(mode="json") for name, out in shapes.items()}


def test_every_entity_a_write_names_carries_its_own_web_link(vault: Vault) -> None:
    """a2kay-x7av: an agent copies a finished markdown link and fails to fill in a template (Sonnet probes, 9/9 against 5/9)."""
    wire = _web_calls(vault, "http://127.0.0.1:7842")

    def link(ref: str) -> str:
        return f"[{ref}](http://127.0.0.1:7842/e/{ref})"

    assert wire["create"]["link"] == link("person/3")
    assert wire["update"]["link"] == link("person/3")
    for name in ("batch", "sweep"):
        written = [item for item in wire[name]["results"] if "ref" in item]  # type: ignore[attr-defined]
        assert written
        assert all(item["link"] == link(item["ref"]) for item in written)
        assert "link" not in wire[name]  # the call itself names no entity
    refused = [item for item in wire["batch"]["results"] if "code" in item]  # type: ignore[attr-defined]
    assert refused
    assert all("link" not in item for item in refused)  # nothing was written, nothing to open
    assert "link" not in wire["read"]


def test_a_write_with_no_web_base_carries_no_link(vault: Vault) -> None:
    """Stdio, a job and the CLI have no web UI to link to: nothing is said, not even a null."""
    wire = _web_calls(vault, None)
    assert all("link" not in out and "cite_as" not in out for out in wire.values())
    assert all("link" not in item for out in wire.values() for item in out.get("results", []))  # type: ignore[attr-defined]

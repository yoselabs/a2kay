"""Tests for MetaRouter.intro — the discovery handshake (ADR 0015)."""

from __future__ import annotations

import inspect
import re
import typing
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.write_scope import WriteScope
from a2kay.routers.meta import MetaRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.audit_middleware import AuditEmitter
from a2kay.services.audit_store import AuditStore
from a2kay.services.discovery import must_lines
from a2kay.services.validation import ValidationService
from a2kay.verb_derivation import derive_descriptors
from a2kay.wire.models import IntroResult
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore


def _setup(tmp_path: Path) -> tuple[MetaRouter, EntityRouter, VaultLayout, OntologyStore, GraphStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    emitter = AuditEmitter(store=audit, instance="kay-test")
    entity = v.entity_router()
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope())
    entity.audit = emitter
    meta.audit = emitter
    return meta, entity, layout, ontology, graph


def test_default_intro_returns_all_sections(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text("## global\n\nrule\n", encoding="utf-8")
    out = run(meta.intro())
    for name in ("copilot", "user", "map", "skills", "ontology", "stats", "constitution"):
        assert getattr(out, name) is not None, name
    wire = out.model_dump(mode="json")
    for gone in ("where_to_look", "memory", "inbox", "verification"):
        assert gone not in IntroResult.model_fields
        assert gone not in wire


def test_section_filter_narrows_manifest(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology", "stats"]))
    assert out.ontology is not None
    assert out.stats is not None
    assert out.copilot is None
    assert out.map is None
    assert out.user is None
    assert out.skills is None


@pytest.mark.parametrize("name", ["types", "memory", "where_to_look"])
def test_an_unknown_section_is_refused(tmp_path: Path, name: str) -> None:
    """discovery-handshake: a name that is no section fails, never is ignored."""
    meta, *_ = _setup(tmp_path)
    with pytest.raises(InvalidArgumentError) as err:
        run(meta.intro(sections=[name]))
    assert err.value.details["argument"] == "sections"
    assert {"ontology", "map"} <= set(err.value.details["allowed"])


def test_ontology_section_lists_each_kind_once(tmp_path: Path) -> None:
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"]))
    assert out.ontology is not None
    names = [k.name for k in out.ontology]
    assert sorted(names) == sorted(ontology.names())


def test_intro_pairs_each_kind_with_its_when_to_use(tmp_path: Path) -> None:
    """discovery-handshake (lean-ontology): intro surfaces each shipped kind paired
    with its `when_to_use` trigger, and carries no per-kind field schema."""
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"]))
    assert out.ontology is not None
    # kernel's 15 kinds (10 original + list/list_item/journal/stage
    # + dropped_file) + k's 3 additions (scoping_doc, profile, org) = 18.
    assert len(out.ontology) == 20
    for kind in out.ontology:
        assert kind.when_to_use, f"{kind.name} missing when_to_use trigger"
        assert kind.when_to_use == ontology.get(kind.name).when_to_use
        # No per-kind field schema on the intro menu.
        assert not hasattr(kind, "fields")


def test_ontology_section_surfaces_shape(tmp_path: Path) -> None:
    """Shape is write-time structure, so it is L1-only (lean-l0-ontology D1)."""
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology"], detail=True))
    assert out.ontology is not None
    by_name = {k.name: k for k in out.ontology}
    project, decision = by_name["project"].structure, by_name["decision"].structure
    assert project is not None
    assert decision is not None
    assert project.shape == "container"
    assert decision.shape == "leaf"


def test_stats_reflect_the_live_graph(tmp_path: Path) -> None:
    meta, entity, _l, _o, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P", body="Notes.\n"))
    out = run(meta.intro(sections=["stats"]))
    assert out.stats is not None
    assert out.stats.nodes_total == len(graph.all_nodes(visibility=FULL)) == 1
    assert out.stats.broken_refs == len(graph.broken_refs_seen(visibility=FULL))
    assert "per_type" not in out.stats.model_dump()


def test_l0_caps_the_map_and_l1_says_more(tmp_path: Path) -> None:
    meta, entity, *_ = _setup(tmp_path)
    for i in range(6):
        run(entity.create(type_="project", id_=str(i + 1), title=f"P{i}", body="Notes.\n"))
    l0 = run(meta.intro(sections=["map"]))
    l1 = run(meta.intro(sections=["map"], detail=True))
    assert l0.map is not None and l1.map is not None
    [project] = [k for k in l0.map.kinds if k.kind == "project"]
    assert project.count == 6
    assert len(project.recent) == 2
    assert len(next(k for k in l1.map.kinds if k.kind == "project").recent) == 5


def test_detail_expands_prose(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.prompt_path.write_text("# prompt\n\n" + ("word " * 400), encoding="utf-8")
    l0 = run(meta.intro(sections=["copilot"], detail=False))
    l1 = run(meta.intro(sections=["copilot"], detail=True))
    assert l0.copilot is not None and l1.copilot is not None
    assert len(l1.copilot.text or "") > len(l0.copilot.text or "")


def test_missing_profile_does_not_error(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(sections=["user"]))
    assert out.user is not None
    assert out.user.text is None


def test_intro_constitution_carries_global_and_scope_spine(tmp_path: Path) -> None:
    """intro's constitution section = global body + the non-global scope headings, NOT the
    full scoped bodies (those are the write-time slice on ontology.describe)."""
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text(
        "## global\n\nEvery entity earns its structure.\n\n## statements\n\n- Confidence never becomes basis.\n",
        encoding="utf-8",
    )
    out = run(meta.intro(sections=["constitution"]))
    assert out.constitution is not None
    assert "Every entity earns its structure." in (out.constitution.vault_rules or "")
    assert "statements" in out.constitution.scopes
    # The scoped body is NOT inlined at connect-time.
    assert "Confidence never becomes basis" not in (out.constitution.vault_rules or "")


def test_intro_constitution_without_the_vaults_file_is_the_shipped_rules_engine_first(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.unlink(missing_ok=True)  # the owner's own rules may be absent (ADR 0056)
    out = run(meta.intro(sections=["constitution"]))
    assert out.constitution is not None
    assert out.constitution.vault_rules is None
    assert "admission ladder" in (out.constitution.engine_rules or "")
    assert "## Writing entities" in (out.constitution.engine_rules or "")
    assert list(out.constitution.model_dump()) == ["engine_rules", "plugin_rules", "scopes"]  # the engine's come first
    layout.config_path.write_text("engine_constitution: false\n", encoding="utf-8")
    after = run(meta.intro(sections=["constitution"])).constitution
    assert after is not None and after.engine_rules is None
    assert (after.plugin_rules or "").startswith("This is an analyst's notebook")


def test_l0_serialized_size_is_bounded(tmp_path: Path) -> None:
    """L0 default manifest stays compact (≈400-token target → char ceiling)."""
    meta, entity, *_ = _setup(tmp_path)
    for i in range(20):
        run(entity.create(type_="project", id_=str(i + 1), title=f"Project number {i}", body="Notes.\n"))
    out = run(meta.intro())
    size = len(out.model_dump_json())
    # Ceiling already sat at 4517 on main before observation/purchase_list (pre-existing
    # ontology growth from decision/source), which added ~78 chars — bumped past that
    # combined size, not blown open by this change alone. register-journal-stage-kinds
    # adds 4 more first-class kernel kinds (register, list_item, journal, stage) to
    # the always-on ontology menu, growing L0 to ~6.3K chars — bumped again accordingly.
    # Revisit if it keeps climbing (a lean-ontology L0/L1 split is the eventual fix).
    # attachment-ingestion adds a 15th kernel kind (`dropped_file`) to the always-on menu
    # plus an `inbox` section (~40 chars when empty) — ~200 total. Its `when_to_use` was
    # deliberately kept to one line; the rationale lives in ADR 0034, not the type menu.
    # This is the third bump, and the L0/L1 split is now overdue rather than eventual.
    assert size < 6800, f"L0 manifest too large: {size} chars"


def test_l0_stays_bounded_with_open_asks(tmp_path: Path) -> None:
    """The `asks` section must fit inside the ceiling: at L0 it is a count."""
    meta, entity, _layout, _ontology, _graph = _setup(tmp_path)
    for i in range(20):
        run(entity.create(type_="ask", title=f"Does document {i} back the assessment?", fields={"asked_by": "test"}))

    out = run(meta.intro())
    assert out.asks is not None
    assert out.asks.total == 20
    assert len(out.model_dump_json()) < 6800


def test_intro_description_is_self_orienting(tmp_path: Path) -> None:
    """discovery-handshake: the description says to call it first, names what it returns,
    and never talks about storage."""
    doc = inspect.getdoc(MetaRouter.intro) or ""
    lowered = doc.lower()
    assert "first" in lowered
    for named in ("owner", "kinds", "live", "new", "routes", "intro(kind="):
        assert named in lowered, named
    for word in ("path", "file", "folder", "frontmatter"):
        assert not re.search(rf"\b{word}s?\b", lowered), word


def test_intro_discoverable_without_server_instructions(tmp_path: Path) -> None:
    """intro is a normally-exposed MCP verb — no server.instructions dependency."""
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    meta_tools = {d.name: d for d in derive_descriptors(c.meta_router)}
    # Verbs carry their slug-qualified canonical name.
    assert "meta_intro" in meta_tools
    assert "mcp" in meta_tools["meta_intro"].expose  # on the flat catalog, not CLI-only
    assert meta_tools["meta_intro"].mcp_name == "intro"


# --- map (discovery-handshake: intro maps the vault from the graph) ---------------------


def test_the_map_counts_and_orders_by_domain_time(tmp_path: Path) -> None:
    """Three inbox items created in one go: `recent` follows `arrived_at`, not `created`."""
    meta, entity, *_ = _setup(tmp_path)
    refs = {}
    for arrived in ("2026-07-20", "2026-06-01", "2026-07-03"):
        made = run(entity.create(type_="inbox", title=f"Arrived {arrived}", fields={"arrived_at": f"{arrived}T09:00:00Z"}))
        refs[arrived] = made.ref
    run(entity.create(type_="project", title="Contoso audit", body="Notes.\n"))
    out = run(meta.intro())
    assert out.map is not None
    kinds = [k.kind for k in out.map.kinds]
    assert kinds.index("inbox") < kinds.index("project")
    [inbox] = [k for k in out.map.kinds if k.kind == "inbox"]
    assert inbox.count == 3
    assert [r.ref for r in inbox.recent] == [refs["2026-07-20"], refs["2026-07-03"]]


def test_live_counts_the_live_class(tmp_path: Path) -> None:
    meta, entity, _l, ontology, _g = _setup(tmp_path)
    project = ontology.get("project")
    status = FieldSpec(
        name="status",
        enum=("scoping", "active", "blocked", "closed", "done"),
        classes={"live": ("active", "blocked"), "done": ("closed",)},
        default="scoping",
    )
    ontology.upsert(project.model_copy(update={"fields": tuple(status if f.name == "status" else f for f in project.fields)}))
    for state in ("active", "blocked", "closed"):
        run(entity.create(type_="project", title=f"Fabrikam {state}", fields={"status": state}, body="Notes.\n"))
    out = run(meta.intro(sections=["map"]))
    assert out.map is not None
    [row] = [k for k in out.map.kinds if k.kind == "project"]
    assert row.live == 2


def test_live_is_absent_when_the_kind_declares_no_live_class(tmp_path: Path) -> None:
    meta, entity, *_ = _setup(tmp_path)
    run(entity.create(type_="org", title="Acme"))
    out = run(meta.intro(sections=["map"]))
    assert out.map is not None
    [row] = [k for k in out.map.kinds if k.kind == "org"]
    assert row.live is None
    assert "live" not in row.model_dump(mode="json")


def test_a_route_is_rendered_only_where_it_applies(tmp_path: Path) -> None:
    meta, entity, _l, ontology, _g = _setup(tmp_path)
    ontology.delete("journal")
    run(entity.create(type_="inbox", title="A dictated idea"))
    out = run(meta.intro(sections=["map"]))
    assert out.map is not None
    calls = [r.call for r in out.map.routes]
    assert any(c.startswith('find(type="inbox"') for c in calls), calls
    assert not any("journal" in r.call or "journal" in r.ask for r in out.map.routes)


# --- intro(kind=…) ---------------------------------------------------------------------


def test_intro_kind_returns_one_kinds_structure(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(kind="inbox"))
    assert out.kind is not None
    kind = out.kind
    assert kind.kind == "inbox"
    assert kind.when_to_use
    assert kind.time == ["arrived_at"]
    fields = {f.name: f for f in kind.fields}
    assert fields["title"].required is True
    status = fields["status"]
    assert status.enum == ["new", "parked", "triaged", "absorbed", "dropped"]
    assert status.default == "new"
    assert status.classes == {"open": ["new", "parked"], "done": ["triaged", "absorbed", "dropped"]}
    for section in ("user", "map", "ontology", "stats", "copilot"):
        assert getattr(out, section) is None, section


def test_an_inline_kind_shows_as_a_field_of_its_owner(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    person = run(meta.intro(kind="person")).kind
    assert person is not None
    [employment] = [f for f in person.fields if f.name == "employment"]
    assert employment.fields is not None
    assert {"company", "role", "since", "until"} <= {f.name for f in employment.fields}
    inline = run(meta.intro(kind="employment")).kind
    assert inline is not None
    assert inline.inline_in == ["person"]
    assert {"company", "role"} <= {f.name for f in inline.fields}
    [company] = [f for f in inline.fields if f.name == "company"]
    assert company.type == "link[org]"


# --- intro(kind=…) is the kind's whole contract (a2kay-6x01.4, ADR 0052) ------------------


def test_intro_kind_carries_every_rule_a_write_applies(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    experiment = run(meta.intro(kind="experiment")).kind
    call = run(meta.intro(kind="conversation")).kind
    observation = run(meta.intro(kind="observation")).kind
    assert experiment is not None and call is not None and observation is not None

    assert experiment.guidance is not None and experiment.guidance.startswith("Body sections: What we test, Outcomes")
    assert experiment.body is not None and experiment.body.policy == "expected"
    assert experiment.rules == ["when status is running or done: the body needs a `## Outcomes` section"]
    assert [f.required_when for f in experiment.fields if f.name == "result"] == [["status is done"]]
    assert experiment.placement == "{parent_path}/experiments/{id}-{slug}.md; a create names a parent (project or research)"
    assert experiment.id is not None and experiment.id.startswith("number:")

    assert call.id is not None and "minted from started_at" in call.id and "nothing else goes in it" in call.id
    assert call.attach is not None and "local_file" in call.attach
    # The vault's rules for the fields the kind declares come with it: an observation has `strength`.
    assert observation.constitution is not None and "Strength describes the evidence" in observation.constitution


#: What one kind's contract may cost an agent's context. Measured at ADR 0052: the largest kernel
#: kind (observation, with the vault's `strength` rules) is 4,463 B; the budget leaves room for one
#: more rule section, and a kind past it says too much for one read. ADR 0055 spent it: observation
#: carries its five tests (`## nature`) and its new fields at 5,044 B, after the document and inbox
#: rules moved off `strength` to the fields only those kinds declare.
_KIND_BUDGET = 5_120


def test_every_kinds_contract_fits_its_budget(tmp_path: Path) -> None:
    meta, _, _, ontology, _ = _setup(tmp_path)
    for kind in ontology.schemas:
        out = run(meta.intro(kind=kind)).kind
        assert out is not None
        size = len(out.model_dump_json().encode())
        assert size <= _KIND_BUDGET, f"intro(kind={kind!r}) is {size} B, over {_KIND_BUDGET} B"


def test_describe_and_intro_kind_read_one_contract(tmp_path: Path) -> None:
    """The CLI's `ontology describe` and the agent's `intro(kind=…)` cannot drift: same fields, same
    guidance, same body, the same scoped rules."""
    meta, _, layout, ontology, _ = _setup(tmp_path)
    router = OntologyRouter(ontology, ValidationService(schemas=ontology), constitution_path=layout.constitution_path)
    for kind in ontology.schemas:
        described = run(router.describe(type_=kind))
        intro = run(meta.intro(kind=kind)).kind
        assert intro is not None
        assert described.fields == intro.fields, kind
        assert " ".join(described.guidance.split()) == (intro.guidance or ""), kind
        assert intro.body is not None, kind
        assert intro.body.policy in {described.body or "optional", "derived"}, kind
        assert intro.constitution is None or intro.constitution in (described.constitution or ""), kind


def _rule_types() -> list[str]:
    """Every field of a kind that declares a rule over several fields: a tuple of specs that carry `fields`."""
    named: list[str] = []
    for name, info in EntityType.model_fields.items():
        spec = next((a for a in typing.get_args(info.annotation) if isinstance(a, type) and issubclass(a, BaseModel)), None)
        if spec is not None and "fields" in spec.model_fields and "name" not in spec.model_fields:
            named.append(name)
    return named


def test_must_states_every_rule_type_a_kind_can_declare() -> None:
    """`must` is one line per `exactly_one`, `any_of` and `at_most_one` rule; a rule type the kind model gains
    and `must_lines` does not state fails here."""
    declared = {
        "exactly_one": [{"fields": ["a", "b"]}],
        "any_of": [{"fields": ["c", "d", "e"]}],
        "at_most_one": [{"fields": ["f", "g"]}],
    }
    assert sorted(_rule_types()) == sorted(declared)
    schema = EntityType.model_validate(
        {"name": "probe", "id": {"type": "number"}, "file_pattern": "{id}.md", "shape": "leaf", "fields": [], **declared}
    )
    assert must_lines(schema) == ["exactly one of a, b", "at least one of c, d, e", "at most one of f, g"]


def test_intro_kind_states_what_provenance_needs(tmp_path: Path) -> None:
    meta, _, _, ontology, _ = _setup(tmp_path)
    for kind, schema in ontology.schemas.items():
        out = run(meta.intro(kind=kind)).kind
        assert out is not None
        assert (out.must is None) == (not [*schema.exactly_one, *schema.any_of, *schema.at_most_one]), kind
    observation = run(meta.intro(kind="observation")).kind
    decision = run(meta.intro(kind="decision")).kind
    assert observation is not None and observation.must == ["exactly one of derived_from, source_lost"]
    assert decision is not None and decision.must == [
        "at least one of derived_from, source_lost",
        "at most one of derived_from, source_lost",
    ]

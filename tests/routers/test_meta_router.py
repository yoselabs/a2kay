"""Tests for MetaRouter.intro — the discovery handshake (ADR 0015)."""

from __future__ import annotations

import inspect
import re
import typing
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel

from a2kay.core import constitution as constitution_mod
from a2kay.core.call_context import Call, entered
from a2kay.core.schema import EntityType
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


def test_default_intro_is_the_first_screen(tmp_path: Path) -> None:
    """The owner, the kinds by group, the find-first line, the kernel brief and the pointer; what is empty or stock is left out."""
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text("## global\n\nrule\n", encoding="utf-8")
    out = run(meta.intro())
    for name in ("user", "groups", "find_first", "constitution", "next"):
        assert getattr(out, name) is not None, name
    for name in ("ontology", "stats", "skills", "asks", "copilot"):
        assert getattr(out, name) is None, name  # opt-in, empty or the stock text
    assert "map" not in IntroResult.model_fields
    assert "empty" not in IntroResult.model_fields
    wire = out.model_dump(mode="json")
    for gone in ("where_to_look", "memory", "inbox", "verification"):
        assert gone not in IntroResult.model_fields
        assert gone not in wire


def test_section_filter_narrows_manifest(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(sections=["ontology", "stats"]))
    assert out.ontology is not None
    assert out.stats is not None
    assert out.groups is None
    assert out.user is None
    assert out.constitution is None


@pytest.mark.parametrize("name", ["types", "memory", "where_to_look"])
def test_an_unknown_section_is_refused(tmp_path: Path, name: str) -> None:
    """discovery-handshake: a name that is no section fails, never is ignored."""
    meta, *_ = _setup(tmp_path)
    with pytest.raises(InvalidArgumentError) as err:
        run(meta.intro(sections=[name]))
    assert err.value.details["argument"] == "sections"
    assert {"ontology", "groups", "constitution"} <= set(err.value.details["allowed"])
    assert "map" not in err.value.details["allowed"]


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
    assert len(out.ontology) == 21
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


def test_intro_constitution_carries_the_global_rules_and_no_scope_spine(tmp_path: Path) -> None:
    """intro's constitution section = the global bodies; the scoped ones are the write-time slice of `intro(kind=...)`."""
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text(
        "## global\n\nEvery entity earns its structure.\n\n## statements\n\n- Confidence never becomes basis.\n",
        encoding="utf-8",
    )
    out = run(meta.intro(sections=["constitution"]))
    assert out.constitution is not None
    assert "Every entity earns its structure." in (out.constitution.vault_rules or "")
    assert "scopes" not in out.constitution.model_dump()
    assert "Confidence never becomes basis" not in (out.constitution.vault_rules or "")


def test_intro_constitution_without_the_vaults_file_is_the_shipped_brief_alone(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.unlink(missing_ok=True)  # the owner's own rules may be absent (ADR 0056)
    out = run(meta.intro(sections=["constitution"]))
    assert out.constitution is not None
    assert out.constitution.vault_rules is None
    assert list(out.constitution.model_dump()) == ["plugin_rules"]
    assert (out.constitution.plugin_rules or "").startswith("An observation is dated and attributed")
    assert "admission ladder" not in (out.constitution.plugin_rules or "")


def test_l0_stays_bounded_with_open_asks(tmp_path: Path) -> None:
    """The `asks` section must fit inside the ceiling: at L0 it is a count."""
    meta, entity, _layout, _ontology, _graph = _setup(tmp_path)
    for i in range(20):
        run(entity.create(type_="ask", title=f"Does document {i} back the assessment?", fields={"asked_by": "test"}))

    out = run(meta.intro())
    assert out.asks is not None
    assert out.asks.total == 20
    assert len(out.model_dump_json()) < 2000


def test_intro_description_is_self_orienting(tmp_path: Path) -> None:
    """discovery-handshake: the description says to call it first, names what it returns,
    and never talks about storage."""
    doc = inspect.getdoc(MetaRouter.intro) or ""
    lowered = doc.lower()
    assert "first" in lowered
    for named in ("owner", "kinds", "find", "routes", "intro(kind="):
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


# --- the first screen leaves out what is empty, stock or the vault's size ------------------------


def test_groups_come_from_the_kinds_and_the_plugin(tmp_path: Path) -> None:
    """A kind says its `group`; the kernel's plugin.yml says what each group is for; a kind with none is in `other`."""
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    ontology.upsert(ontology.get("org").model_copy(update={"group": ""}))
    out = run(meta.intro(sections=["groups"]))
    by_group = {g.group: g for g in out.groups or []}
    assert by_group["record"].kinds.split()[:1] and "observation" in by_group["record"].kinds.split()
    assert "decision" in by_group["reasoning"].kinds.split()
    assert {"project", "research"} <= set(by_group["work"].kinds.split())
    assert "person" in by_group["people"].kinds.split()
    assert {"profile", "ask"} <= set(by_group["system"].kinds.split())
    assert by_group["record"].about
    assert "org" in by_group["other"].kinds.split()
    assert by_group["other"].about is None


def test_the_stock_copilot_text_is_not_sent_but_an_owners_is(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    assert run(meta.intro(sections=["copilot"])).copilot is None  # the seeded stub says only "call intro"
    layout.prompt_path.write_text("# Conventions\n\nHarbour notes name the berth first.\n", encoding="utf-8")
    copilot = run(meta.intro(sections=["copilot"])).copilot
    assert copilot is not None and "name the berth first" in (copilot.text or "")


def test_skills_and_asks_are_sent_only_when_there_are_some(tmp_path: Path) -> None:
    meta, entity, layout, *_ = _setup(tmp_path)
    out = run(meta.intro(sections=["skills", "asks"]))
    assert out.skills is None
    assert out.asks is None
    skill = layout.skills_dir / "triage"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: triage\ndescription: Sort the inbox.\n---\nBody.\n", encoding="utf-8")
    run(entity.create(type_="ask", title="Does document 1 back the assessment?", fields={"asked_by": "test"}))
    out = run(meta.intro(sections=["skills", "asks"]))
    assert out.skills is not None and [s.name for s in out.skills.skills] == ["triage"]
    assert out.asks is not None and out.asks.total == 1


def test_the_first_screen_points_to_find_and_to_the_kind_intro(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro())
    assert out.find_first is not None and "find(type=" in out.find_first and "never guess a ref" in out.find_first
    assert "default" in out.find_first  # an absent summary field is the kind's default (a2kay-rded)
    assert out.next is not None and "intro(kind=[" in out.next and "names its fix" in out.next


# --- routes: what a kind declares is what intro(kind=...) shows ---------------------------


def test_intro_kind_carries_the_routes_the_kind_declares_in_the_callers_spelling(tmp_path: Path) -> None:
    """An agent over MCP reads `find(type="project", …)`; the owner at a terminal reads `a2kay find --type project …`."""
    meta, *_ = _setup(tmp_path)
    with entered(Call(principal="mcp:probe")):
        project = run(meta.intro(kind="project")).kind
        org = run(meta.intro(kind="org")).kind
    assert project is not None and project.routes
    assert {r.ask for r in project.routes} >= {"The latest projects", "Which projects are live"}
    assert all(r.call.startswith('find(type="project"') for r in project.routes), [r.call for r in project.routes]
    assert org is not None and org.routes is None  # a kind may declare none
    terminal = run(meta.intro(kind="project")).kind  # no MCP session: the owner's own terminal
    assert terminal is not None and terminal.routes
    assert all(r.call.startswith("a2kay find --type project") for r in terminal.routes), [r.call for r in terminal.routes]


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
    for section in ("user", "groups", "ontology", "stats", "copilot"):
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
#: rules moved off `strength` to the fields only those kinds declare. ba8o.1 spent 80 B more: every
#: kind that enforces excerpts lists `no_excerpt` beside `excerpts`, instead of a refusal naming it.
_KIND_BUDGET = 5_200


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
        assert (out.must is None) == (not [*schema.exactly_one, *schema.any_of_rules, *schema.at_most_one_rules]), kind
    observation = run(meta.intro(kind="observation")).kind
    decision = run(meta.intro(kind="decision")).kind
    assert observation is not None and observation.must == ["exactly one of derived_from, source_lost"]
    question = run(meta.intro(kind="question")).kind
    assessment = run(meta.intro(kind="assessment")).kind
    assert decision is not None and decision.must == ["exactly one of derived_from, source_lost"]
    assert question is not None and question.must == [
        "at least one of derived_from, source_lost, blocks, positions; not both derived_from and source_lost"
    ]
    assert assessment is not None and assessment.must == [
        "at least one of evidence, derived_from, source_lost; not both derived_from and source_lost"
    ]


# --- a2kay-ba8o.50: intro says each thing once, and `brief` says only fields and rules ----------

_NINE = ["conversation", "doc", "observation", "assessment", "decision", "question", "source", "project", "research"]
_SAID_ONCE_SKIP = {"when_to_use", "id", "ask", "call"}  # a kind's own one-liner, and a route, may echo a neighbour's


def _paragraphs(node: object, out: list[str] | None = None, key: str = "") -> list[str]:
    out = [] if out is None else out
    if isinstance(node, str) and key not in _SAID_ONCE_SKIP:
        out.extend(" ".join(p.split()) for p in node.split("\n\n") if p.strip())
    elif isinstance(node, dict):
        for k, v in node.items():
            _paragraphs(v, out, k)
    elif isinstance(node, list):
        for v in node:
            _paragraphs(v, out, key)
    return out


def test_no_paragraph_appears_twice_in_one_intro_result_even_when_the_vault_file_copies_the_kernel(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    kernel = constitution_mod.plugin_rules(("kernel",))
    layout.constitution_path.write_text(
        "\n\n".join(f"## {scope}\n\n{body}" for scope, body in kernel.sections.items()),  # the vault repeats the kernel's rules
        encoding="utf-8",
    )
    for named in (_NINE, ["conversation"]):
        out = run(meta.intro(kind=named))
        said = _paragraphs(out.model_dump(exclude_none=True))
        assert [p for p in said if len(p) > 60 and said.count(p) > 1] == []


def test_the_nine_kinds_a_filing_session_reads_fit_in_a_size_pin(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    full = len(run(meta.intro(kind=_NINE)).model_dump_json(exclude_none=True).encode())
    brief = len(run(meta.intro(kind=_NINE, brief=True)).model_dump_json(exclude_none=True).encode())
    assert full < 30_000, full
    assert brief < 22_000 and brief < full, brief


def test_brief_is_fields_and_rules_only(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    kind = run(meta.intro(kind="observation", brief=True)).kind
    assert kind is not None and kind.fields and kind.constitution and kind.body is not None
    assert kind.when_to_use == "" and kind.guidance is None
    assert kind.parents is None and kind.children is None and kind.routes is None and kind.attach is None
    whole = run(meta.intro(kind="observation")).kind
    assert whole is not None and whole.guidance and whole.when_to_use
    assert [f.name for f in kind.fields] == [f.name for f in whole.fields]

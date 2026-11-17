"""Tests for MetaRouter.intro — the discovery handshake (ADR 0015)."""

from __future__ import annotations

import inspect
import re
import typing
from typing import TYPE_CHECKING, Literal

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


def test_default_intro_is_a_bounded_plugin_directory(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.constitution_path.write_text("## global\n\nPrivate harbor conventions.\n", encoding="utf-8")
    out = run(meta.intro())
    assert out.catalog is not None and 0 < len(out.catalog.items) <= 8
    assert {card.name for card in out.catalog.items} >= {"core", "kernel", "owner"}
    for name in ("user", "groups", "ontology", "stats", "skills", "copilot", "constitution"):
        assert getattr(out, name) is None
    assert "Private harbor" not in out.model_dump_json()
    assert out.build and out.next


@pytest.mark.parametrize(
    ("base", "line"),
    [
        ("http://localhost:7842", "[ref](http://localhost:7842/e/{ref})"),
        ("https://kay.example.com/kay", "[ref](https://kay.example.com/kay/e/{ref})"),
        (None, None),  # stdio, a job, a CLI call: no web UI to link to, so no line to invent
    ],
)
def test_the_overview_states_the_web_link_pattern_the_caller_can_reach(tmp_path: Path, base: str | None, line: str | None) -> None:
    meta, *_ = _setup(tmp_path)
    with entered(Call(principal="mcp:claude", web_base=base)):
        out = run(meta.intro())
    assert out.next is not None
    if line is None:
        assert "/e/" not in out.next
    else:
        assert line in out.next
    assert set(out.model_dump(exclude_none=True)) <= {"catalog", "next", "asks", "build"}  # no new wire field


@pytest.mark.parametrize("view", ["user", "stats", "constitution", "skills", "asks", "copilot"])
def test_focused_views_do_not_expand_unrelated_sections(
    tmp_path: Path, view: Literal["user", "stats", "constitution", "skills", "asks", "copilot"]
) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    layout.prompt_path.write_text("Authored harbor conventions.", encoding="utf-8")
    out = run(meta.intro(view=view))
    wire = out.model_dump(mode="json")
    assert view in wire
    assert set(wire) <= {view, "revision", "next", "next_call"}
    assert out.revision


@pytest.mark.parametrize(
    "args",
    [
        {"view": "stats", "kinds": ["project"]},
        {"view": "user", "plugin": "kernel"},
        {"plugin": "kernel", "kinds": ["project"]},
        {"group": "work"},
        {"view": "stats", "purpose": "write"},
        {"purpose": "read"},
        {"kinds": []},
        {"kinds": [" "]},
        {"kinds": ["project"], "cursor": "other"},
        {"view": "all"},
        {"view": "everything"},
        {"view": "memory"},
    ],
)
def test_invalid_selector_combinations_are_focused_refusals(tmp_path: Path, args: dict[str, typing.Any]) -> None:
    meta, *_ = _setup(tmp_path)
    with pytest.raises(InvalidArgumentError) as err:
        run(meta.intro(**args))
    assert err.value.hint
    assert len(str(err.value)) < 400


def test_catalog_navigation_names_each_registered_kind_once(tmp_path: Path) -> None:
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    root = run(meta.intro()).catalog
    assert root is not None
    names = []
    for plugin in root.items:
        group_cards = []
        group_cursor = None
        for _ in range(100):
            groups = run(meta.intro(plugin=plugin.name, cursor=group_cursor)).catalog
            assert groups is not None
            group_cards.extend(groups.items)
            group_cursor = groups.next_cursor
            if group_cursor is None:
                break
        for group in group_cards:
            cursor = None
            for _ in range(100):
                leaf = run(meta.intro(plugin=plugin.name, group=group.name, cursor=cursor)).catalog
                assert leaf is not None
                names.extend(card.name for card in leaf.items if card.category == "kind")
                cursor = leaf.next_cursor
                if cursor is None:
                    break
    assert sorted(names) == sorted({*ontology.names(), *ontology.inline_kinds})
    assert len(names) == len(set(names))


def test_plugin_cards_expose_purpose_without_write_schema_or_counts(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    groups = run(meta.intro(plugin="kernel")).catalog
    assert groups is not None
    assert all(card.about and card.category == "group" for card in groups.items)
    leaf = run(meta.intro(plugin="kernel", group="work")).catalog
    assert leaf is not None and leaf.items
    for card in leaf.items:
        assert card.about and card.next.args.get("kinds")
        assert "fields" not in card.model_dump() and "count" not in card.model_dump()


def test_stats_reflect_the_live_graph(tmp_path: Path) -> None:
    meta, entity, _l, _o, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="1", title="P", body="Notes.\n"))
    out = run(meta.intro(view="stats"))
    assert out.stats is not None
    assert out.stats.nodes_total == len(graph.all_nodes(visibility=FULL)) == 1
    assert out.stats.broken_refs == len(graph.broken_refs_seen(visibility=FULL))
    assert "per_type" not in out.stats.model_dump()


def test_explicit_prompt_view_returns_all_authored_prose(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    text = "# prompt\n\n" + ("word " * 400)
    layout.prompt_path.write_text(text, encoding="utf-8")
    focused = run(meta.intro(view="copilot"))
    assert focused.copilot is not None
    assert focused.copilot.text == text.strip()
    assert run(meta.intro()).copilot is None


def test_missing_profile_does_not_error(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(view="user"))
    assert out.user is not None and out.user.status == "missing"
    assert out.user.text is None


def test_explicit_constitution_has_complete_global_rules_without_scope_spine(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    rules = "Every entity earns its structure. " * 40
    layout.constitution_path.write_text("## global\n\n" + rules + "\n\n## statements\n\nConfidence never becomes basis.\n")
    out = run(meta.intro(view="constitution"))
    assert out.constitution is not None
    assert (out.constitution.vault_rules or "").strip() == rules.strip()
    assert "scopes" not in out.constitution.model_dump()
    assert "engine_rules" not in out.constitution.model_dump()
    contract = run(meta.intro(kinds=["observation"], purpose="write"))
    assert contract.complete is False and contract.global_rules is None
    assert contract.next_call is not None
    assert contract.next_call.args == {"view": "constitution"}
    follow = run(meta.intro(view="constitution"))
    assert follow.constitution is not None
    assert (follow.constitution.vault_rules or "").strip() == rules.strip()
    assert len(contract.model_dump_json().encode()) <= 5400


def test_intro_asks_lists_only_the_open_ones(tmp_path: Path) -> None:
    meta, entity, *_ = _setup(tmp_path)
    for i in range(20):
        run(entity.create(type_="ask", title=f"Question {i}", fields={"asked_by": "test"}))
    out = run(meta.intro(view="asks"))
    assert out.asks is not None and out.asks.total == 20
    assert len(out.asks.asks) == 8 and out.next_call is not None
    assert len(out.model_dump_json()) < 2000


def test_intro_description_is_self_orienting(tmp_path: Path) -> None:
    lowered = (inspect.getdoc(MetaRouter.intro) or "").lower()
    for named in ("plugins", "kinds", "find", "read", "view", "purpose", "cursor"):
        assert named in lowered
    assert "first" not in lowered
    for word in ("path", "file", "folder", "frontmatter"):
        assert not re.search(rf"\b{word}s?\b", lowered), word


def test_intro_discoverable_without_server_instructions(tmp_path: Path) -> None:
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    meta_tools = {d.name: d for d in derive_descriptors(c.meta_router)}
    assert "meta_intro" in meta_tools
    assert "mcp" in meta_tools["meta_intro"].expose
    assert meta_tools["meta_intro"].mcp_name == "intro"


def test_a_manifest_kind_without_a_group_remains_reachable(tmp_path: Path) -> None:
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    ontology.upsert(ontology.get("org").model_copy(update={"group": ""}))
    leaf = run(meta.intro(plugin="kernel", group="other")).catalog
    assert leaf is not None
    assert "org" in [card.name for card in leaf.items]


def test_the_stock_copilot_text_is_not_sent_but_an_owners_is(tmp_path: Path) -> None:
    meta, _e, layout, *_ = _setup(tmp_path)
    assert run(meta.intro(view="copilot")).copilot is None
    layout.prompt_path.write_text("# Conventions\n\nHarbour notes name the berth first.\n", encoding="utf-8")
    copilot = run(meta.intro(view="copilot")).copilot
    assert copilot is not None and "name the berth first" in (copilot.text or "")


def test_skills_and_asks_are_explicit_even_when_empty(tmp_path: Path) -> None:
    meta, entity, layout, *_ = _setup(tmp_path)
    skills, asks = run(meta.intro(view="skills")).skills, run(meta.intro(view="asks")).asks
    assert skills is not None and skills.skills == []
    assert asks is not None and asks.total == 0
    skill = layout.skills_dir / "triage"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: triage\ndescription: Sort the inbox.\n---\nBody.\n", encoding="utf-8")
    run(entity.create(type_="ask", title="Does document 1 back the assessment?", fields={"asked_by": "test"}))
    skills, asks = run(meta.intro(view="skills")).skills, run(meta.intro(view="asks")).asks
    assert skills is not None and skills.total == 1 and [s.name for s in skills.skills] == ["triage"]
    assert asks is not None and asks.total == 1


# --- routes: what a kind declares is what intro(kinds=[...]) shows ---------------------------


def test_intro_kind_carries_the_routes_the_kind_declares_in_the_callers_spelling(tmp_path: Path) -> None:
    """An agent over MCP reads `find(type="project", …)`; the owner at a terminal reads `a2kay find --type project …`."""
    meta, *_ = _setup(tmp_path)
    with entered(Call(principal="mcp:probe")):
        project = run(meta.intro(purpose="read", kinds=["project"])).kinds[0]
        org = run(meta.intro(purpose="read", kinds=["org"])).kinds[0]
    assert project is not None and project.routes
    assert {r.ask for r in project.routes} >= {"The latest projects", "Which projects are live"}
    assert all(r.call.startswith('find(type="project"') for r in project.routes), [r.call for r in project.routes]
    assert org is not None and org.routes is None  # a kind may declare none
    terminal = run(meta.intro(purpose="read", kinds=["project"])).kinds[0]  # no MCP session: the owner's own terminal
    assert terminal is not None and terminal.routes
    assert all(r.call.startswith("a2kay find --type project") for r in terminal.routes), [r.call for r in terminal.routes]


# --- intro(kinds=[…]) ---------------------------------------------------------------------


def test_intro_kind_returns_one_kinds_structure(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    out = run(meta.intro(purpose="write", kinds=["inbox"]))
    assert out.kinds[0] is not None
    kind = out.kinds[0]
    assert kind.kind == "inbox"
    assert kind.when_to_use
    read = run(meta.intro(kinds=["inbox"])).kinds[0]
    assert read is not None and read.time == ["arrived_at"]
    fields = {f.name: f for f in kind.fields}
    assert fields["title"].required is True
    status = fields["status"]
    assert status.enum == ["new", "parked", "triaged", "absorbed", "dropped"]
    assert status.default == "new"
    assert status.classes == {"open": ["new", "parked"], "done": ["triaged", "absorbed", "dropped"]}
    for section in ("user", "groups", "ontology", "stats", "copilot"):
        assert getattr(out, section) is None, section


def test_an_inline_kind_shows_as_a_field_of_its_owner(tmp_path: Path) -> None:
    meta, _e, _l, ontology, _g = _setup(tmp_path)
    person = run(meta.intro(purpose="write", kinds=["person"])).kinds[0]
    assert person is not None
    [employment] = [f for f in person.fields if f.name == "employment"]
    assert employment.fields is not None
    assert {"company", "role", "since", "until"} <= {f.name for f in employment.fields}
    inline = run(meta.intro(purpose="write", kinds=["employment"])).kinds[0]
    assert inline is not None
    assert inline.inline_in == ["person"]
    assert {"company", "role"} <= {f.name for f in inline.fields}
    [company] = [f for f in inline.fields if f.name == "company"]
    assert company.type == "link[org]"

    # A file kind wins a shared name, as it does for validation and write contracts.
    ontology.upsert(
        ontology.get("doc").model_copy(update={"name": "employment", "file_pattern": "Employment/{id}.md", "root_pattern": None})
    )
    reading = run(meta.intro(kinds=["employment"])).kinds[0]
    assert reading is not None
    assert "doc_type" in [field.name for field in reading.filters or []]


# --- intro(kinds=[…]) is the kind's whole contract (a2kay-6x01.4, ADR 0052) ------------------


def test_intro_kind_carries_every_rule_a_write_applies(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    experiment = run(meta.intro(purpose="write", kinds=["experiment"])).kinds[0]
    call = run(meta.intro(purpose="write", kinds=["conversation"])).kinds[0]
    observation = run(meta.intro(purpose="write", kinds=["observation"])).kinds[0]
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
_KIND_BUDGET = 5_120


def test_every_kinds_contract_fits_its_budget(tmp_path: Path) -> None:
    meta, _, _, ontology, _ = _setup(tmp_path)
    for kind in ontology.schemas:
        out = run(meta.intro(purpose="write", kinds=[kind])).kinds[0]
        assert out is not None
        size = len(out.model_dump_json().encode())
        assert size <= _KIND_BUDGET, f"intro(kinds={kind!r}) is {size} B, over {_KIND_BUDGET} B"


def test_describe_and_intro_kind_read_one_contract(tmp_path: Path) -> None:
    """The CLI's `ontology describe` and the agent's `intro(kinds=[…])` cannot drift: same fields, same
    guidance, same body, the same scoped rules."""
    meta, _, layout, ontology, _ = _setup(tmp_path)
    router = OntologyRouter(ontology, ValidationService(schemas=ontology), constitution_path=layout.constitution_path)
    for kind in ontology.schemas:
        described = run(router.describe(type_=kind))
        intro = run(meta.intro(purpose="write", kinds=[kind])).kinds[0]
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
        out = run(meta.intro(purpose="write", kinds=[kind])).kinds[0]
        assert out is not None
        assert (out.must is None) == (not [*schema.exactly_one, *schema.any_of_rules, *schema.at_most_one_rules]), kind
    observation = run(meta.intro(purpose="write", kinds=["observation"])).kinds[0]
    decision = run(meta.intro(purpose="write", kinds=["decision"])).kinds[0]
    assert observation is not None and observation.must == ["exactly one of derived_from, source_lost"]
    question = run(meta.intro(purpose="write", kinds=["question"])).kinds[0]
    assessment = run(meta.intro(purpose="write", kinds=["assessment"])).kinds[0]
    assert decision is not None and decision.must == ["exactly one of derived_from, source_lost"]
    assert question is not None and question.must == [
        "at least one of derived_from, source_lost, blocks, positions; not both derived_from and source_lost"
    ]
    assert assessment is not None and assessment.must == [
        "at least one of evidence, derived_from, source_lost; not both derived_from and source_lost"
    ]


# --- a2kay-ba8o.50: shared contracts preserve rules within the batch budgets -----------------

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
        out = run(meta.intro(purpose="write", kinds=named))
        said = _paragraphs(out.model_dump(exclude_none=True))
        assert [p for p in said if len(p) > 60 and said.count(p) > 1] == []


@pytest.mark.parametrize(("count", "budget"), [(6, 18000), (9, 22000)])
def test_a_filing_sessions_kind_contracts_fit_the_size_pins(tmp_path: Path, count: int, budget: int) -> None:
    meta, *_ = _setup(tmp_path)
    batch = len(run(meta.intro(purpose="write", kinds=_NINE[:count])).model_dump_json(exclude_none=True).encode())
    singles = sum(len(run(meta.intro(purpose="write", kinds=[name])).model_dump_json(exclude_none=True).encode()) for name in _NINE[:count])
    assert batch < 30_000, batch
    assert batch < budget and batch < singles, batch


def test_batch_contracts_preserve_each_kinds_guidance(tmp_path: Path) -> None:
    meta, *_ = _setup(tmp_path)
    result = run(meta.intro(purpose="write", kinds=["observation", "decision"]))
    assert result.kinds is not None
    shared = result.shared_fields or []
    for card in result.kinds:
        whole = run(meta.intro(purpose="write", kinds=[card.kind])).kinds[0]
        assert whole is not None
        reconstructed = {f.name: f for f in card.fields} | {shared[index].name: shared[index] for index in card.shared_fields or []}
        assert reconstructed == {f.name: f for f in whole.fields}
        assert card.guidance == whole.guidance
        assert card.when_to_use == whole.when_to_use
        assert [r.kind for r in card.parents or []] == [r.kind for r in whole.parents or []]
        assert card.children is None and whole.children is None
        assert card.body == whole.body
        assert card.rules == whole.rules


def test_the_source_contract_says_how_to_record_a_partial_read_within_the_budget(tmp_path: Path) -> None:
    """A source seen in part (a thumbnail, metadata, a refused download) is recorded lower and says what was not seen
    (a2kay-ba8o.58); `source_type` is free text, so the contract points at the values already in use."""
    c = init_and_build("kay-test", tmp_path / "vault", tmp_path / "config")
    contract = run(c.meta_router.intro(kinds=["source"], purpose="write"))
    (source,) = contract.kinds
    assert "in part" in (source.guidance or "")
    assert "strength" in (source.guidance or "")
    assert "counts=[source_type]" in (source.guidance or "")
    assert len(contract.model_dump_json().encode()) <= 5400

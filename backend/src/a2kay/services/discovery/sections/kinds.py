"""One kind's whole contract, as ``intro(kinds=[…])`` returns it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from a2kay.core.plugin_groups import PluginMetadata
from a2kay.core.schema import children_of, require_type
from a2kay.core.typed_errors import InvalidArgumentError, UnknownTypeError
from a2kay.core.vault import constitution as constitution_svc
from a2kay.core.vault.routes import cli_call, mcp_call
from a2kay.services.discovery.catalog import DiscoveryCatalog
from a2kay.services.discovery.sections.kind_rules import (
    ATTACH_RULE,
    ESCAPE_FIELDS,
    body_rule,
    condition_rules,
    field_definition,
    id_rule,
    must_lines,
    placement_rule,
    required_when,
)
from a2kay.services.query_filter import QueryShape
from a2kay.wire.models import (
    DiscoveryCall,
    IntroResult,
    KindAspect,
    KindField,
    KindFilter,
    KindLink,
    KindStructure,
    Route,
)

if TYPE_CHECKING:
    from a2kay.core.vault.constitution import Constitution
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.ontology_store import OntologyStore


def read_structure(ontology: OntologyStore, kind: str, *, cli: bool = False) -> KindStructure:
    """Query routes, filter values/classes and declared relationships, without write-time rules."""
    query = QueryShape(ontology.schemas, kind)
    filters: list[KindFilter] = []
    relationships: list[KindFilter] = []
    for name in query.names():
        field = query.field(name)
        if field is None:
            continue
        info = KindFilter(
            name=name,
            type="link" if field.is_link else "bool" if field.is_bool else field.kind,
            enum=list(field.allowed) if field.allowed else None,
            classes={key: list(values) for key, values in (field.classes or {}).items()} or None,
            operators=" ".join(field.operators),
            class_operators="= !=" if field.classes else None,
        )
        (relationships if field.is_link else filters).append(info)
    shape = kind_structure(ontology, kind, cli=cli)
    return KindStructure(
        kind=kind,
        when_to_use=shape.when_to_use,
        filters=filters or None,
        relationships=relationships or None,
        time=shape.time,
        parents=shape.parents,
        children=shape.children,
        inline_in=shape.inline_in,
        routes=shape.routes,
    )


def kind_contract(
    ontology: OntologyStore, layout: VaultLayout, named: list[str], *, purpose: Literal["read", "write", "both"], cli: bool
) -> IntroResult:
    """Scoped query/write disclosure with shared definitions and explicit response limits."""
    rules = constitution_svc.plugin_rules(ontology.installed_plugins()).then(constitution_svc.read(layout.constitution_path))
    sent: set[str] = set()
    found = [kind_card(ontology, name, purpose=purpose, rules=rules, sent=sent, batch=len(named) > 1, cli=cli) for name in named]
    catalog = DiscoveryCatalog(ontology, layout)
    guidance = list(
        dict.fromkeys(
            g for name in named for g in catalog.metadata.get(catalog.owners.get(name, ""), PluginMetadata()).guidance_for(purpose)
        )
    )
    result = IntroResult(
        kinds=found,
        purpose=purpose,
        complete=True,
        global_rules=rules.global_body if purpose != "read" else None,
        plugin_guidance=guidance or None,
        shared_fields=share_kind_fields(found) or None,
        shared_queries=share_kind_queries(found) or None,
    )
    if purpose != "read":
        result.next = "Find identities with find(type=..., text=...) or read(ref=...); never guess refs."
    if result.shared_fields or result.shared_queries:
        result.next = " ".join(
            filter(
                None,
                (
                    result.next,
                    "Card shared_fields index root shared_fields; shared_filters/shared_relationships index root shared_queries.",
                ),
            )
        )
    # One kind's write contract: the conversation kind (the largest) is 5355 bytes on a fresh vault and 6480 on the owner's,
    # which carries its own guidance, so 5400 and then 5700 refused it (2026-11-13, a2kay-97rz). Past 5700 the global rules
    # go to the constitution view as before; only the refusal waits for 7000, so the headroom is the owner's to fill.
    shed_rules_at = 5700 if len(named) == 1 else 22000
    budget = 7000 if len(named) == 1 else 22000
    if len(result.model_dump_json().encode()) > shed_rules_at and result.global_rules:
        result.global_rules, result.complete = None, False
        result.next_call = DiscoveryCall(args={"view": "constitution"})
    size = len(result.model_dump_json().encode())
    if size > budget:
        msg = f"{purpose} contract exceeds its response budget ({size} bytes, over a cap of {budget}); refused without omitting rules"
        raise InvalidArgumentError(msg, hint="request fewer kinds, or shorten the authored declaration")
    return result


def kind_card(
    ontology: OntologyStore,
    name: str,
    *,
    purpose: Literal["read", "write", "both"],
    rules: Constitution,
    sent: set[str],
    batch: bool,
    cli: bool,
) -> KindStructure:
    """One selected kind's mode projection, keeping query support separate from write validation."""
    if name not in ontology.schemas and name not in ontology.inline_kinds:
        msg = f"unknown canonical kind: {name[:80]}"
        raise UnknownTypeError(msg, details={"type": name})
    card = (
        read_structure(ontology, name, cli=cli)
        if purpose == "read"
        else kind_structure(ontology, name, constitution=rules, sent=sent, cli=cli)
    )
    if purpose == "write":
        card.routes, card.children, card.time, card.summary = None, None, None, None
        if batch:
            for relative in card.parents or []:
                relative.when_to_use = None
    elif purpose == "both":
        read = read_structure(ontology, name, cli=cli)
        card.filters, card.relationships = read.filters, read.relationships
        card.summary = None
    return card


def share_kind_queries(kinds: list[KindStructure]) -> list[KindFilter]:
    """Share repeated query definitions while retaining each kind's predicates and relationships."""
    declarations: dict[str, list[KindFilter]] = {}
    for kind in kinds:
        for field in [*(kind.filters or []), *(kind.relationships or [])]:
            declarations.setdefault(field.model_dump_json(), []).append(field)
    common = [fields[0] for fields in declarations.values() if len(fields) > 1]
    indexes = {field.model_dump_json(): index for index, field in enumerate(common)}
    for kind in kinds:
        for member in ("filters", "relationships"):
            fields: list[KindFilter] = (kind.filters if member == "filters" else kind.relationships) or []
            setattr(kind, f"shared_{member}", [indexes[f.model_dump_json()] for f in fields if f.model_dump_json() in indexes] or None)
            setattr(kind, member, [f for f in fields if f.model_dump_json() not in indexes] or None)
    return common


def kind_structure(
    ontology: OntologyStore,
    kind: str,
    *,
    constitution: Constitution | None = None,
    sent: set[str] | None = None,
    cli: bool = False,
) -> KindStructure:
    """One kind's whole contract: what ``intro(kinds=[…])`` returns (ADR 0052).

    Every rule a write of the kind applies is here, read off the kind itself: its fields with
    the conditions that require them, its body policy and when an expected body may stay empty,
    the other conditions, what an id is and how one is minted, its handle, where its file goes,
    how a file is attached, its unique fields, and the vault's ``constitution`` sections scoped to
    its fields. ``ontology.describe`` reads the same kind through the same helpers.
    """
    schemas = ontology.schemas
    inline = ontology.inline_kinds
    if kind not in schemas and kind in inline:
        item = inline[kind]
        holders = sorted(s.name for s in schemas.values() for f in s.fields if f.node_kind == kind)
        fields = [field_definition(f) for f in item.fields]
        return KindStructure(kind=kind, when_to_use=item.when_to_use, fields=fields, inline_in=holders or None)
    schema = require_type(schemas, kind)
    parents = [KindLink(kind=p, when_to_use=schemas[p].when_to_use if p in schemas else "") for p in sorted(schema.parents)]
    children = [KindLink(kind=child, when_to_use=schemas[child].when_to_use) for child in children_of(kind, schemas.values())]
    scoped: list[str] = constitution.scoped_to({f.name for f in schema.fields}) if constitution is not None else []
    if sent is not None:
        scoped = [body for body in scoped if body not in sent]
        sent.update(scoped)
    attach = ATTACH_RULE
    if sent is not None:  # the attach shape is the same for every kind: said once per call
        attach = None if ATTACH_RULE in sent else attach
        sent.add(ATTACH_RULE)
    return KindStructure(
        kind=kind,
        when_to_use=schema.when_to_use,
        guidance=" ".join(schema.guidance.split()) or None,
        id=id_rule(schema),
        handle=schema.handle.format if schema.handle is not None else None,
        placement=placement_rule(schema),
        body=body_rule(schema),
        rules=condition_rules(schema) or None,
        must=must_lines(schema) or None,
        unique=schema.unique_labels or None,
        attach=attach,
        time=list(schema.time_fields) or None,
        summary=list(schema.summary) or None,
        fields=[
            field_definition(f, required_when=required_when(schema, f.name))
            for f in schema.fields
            if not f.aspects and f.name not in ESCAPE_FIELDS
        ],
        parents=parents or None,
        children=children or None,
        aspects=[
            KindAspect(name=a.name, fields=[field_definition(f) for f in a.fields], guidance=a.guidance or None)
            for a in ontology.aspects_for(kind)
        ]
        or None,
        constitution="\n\n".join(scoped) or None,
        routes=[Route(ask=r.ask, call=cli_call(r) if cli else mcp_call(r)) for r in schema.routes] or None,
    )


def share_kind_fields(kinds: list[KindStructure]) -> list[KindField]:
    """Share exact field variants, retaining every condition and each kind's applicability."""
    declarations: dict[str, list[KindField]] = {}
    for kind in kinds:
        for field in kind.fields:
            declarations.setdefault(field.model_dump_json(), []).append(field)
    common = [fields[0] for fields in declarations.values() if len(fields) > 1]
    indexes = {field.model_dump_json(): index for index, field in enumerate(common)}
    for kind in kinds:
        kind.shared_fields = [indexes[field.model_dump_json()] for field in kind.fields if field.model_dump_json() in indexes] or None
        kind.fields = [field for field in kind.fields if field.model_dump_json() not in indexes]
    return common

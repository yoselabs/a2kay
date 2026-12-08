"""How hard each check is held: the default severity of every check, the always-block set, and what a write refuses."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.core.schema import CheckName, EntityType, Severity
    from a2kay.services.findings import Finding


# What a kind PROMISES is enforced; what the vault has not caught up to is warned.
# Everything here was "warn" until 2026-08-31, which made the ontology advisory:
# an entity could violate its own kind and still be written (R186#C4). Measured
# before flipping — `graph validate_vault` over K's 6.6k documents reported 0
# broken refs and 0 schema findings against all 10 registered kinds, so turning
# these two to "block" needed no backfill.
DEFAULT_SEVERITY: dict[CheckName, Severity] = {
    # A kind declares a field required; writing an entity without it is the
    # ontology being wrong about its own data. Block.
    "required_field": "block",
    # A body that contradicts its kind (`expected` and empty, `none` and written) is the author and
    # the kind disagreeing about what the kind is FOR. Block, and say what the body is for; a kind
    # that lets a body stay empty in some state says so with a condition's `body: optional` (a
    # refused option). The first save of a document about to be written is one create with a body.
    "body_policy": "block",
    # The rest stay warn, each for its own reason; a write never reports them (ADR 0052):
    #   type_coerce   — a value a write SENDS that does not fit is `wrong_type`, refused; this one
    #                   is a value a file already holds, which the doctor reports.
    #   broken_ref    — a [[wikilink]] or a name in a link field that names nothing yet is a
    #                   supported authoring flow; the indexer binds the pending edge when the target
    #                   appears. A write returns it as a warning (`unbound_link`).
    #   schema_drift  — an unknown kind is refused before validation; this is a kind edited under
    #                   existing entities, the migration case, which the doctor reports.
    "type_coerce": "warn",
    "broken_ref": "warn",
    "schema_drift": "warn",
    "frontmatter_parse": "block",  # always block, per spec
    "id_written_twice": "warn",  # a frontmatter id beside the file name that holds it (ADR 0036, 0050); ratchet posture
    "unplaced_file": "warn",  # a file declaring a kind whose name fits none of its patterns (ADR 0036)
    "relation_as_field": "block",  # a child written as a field: a second way to store it
    "type_mismatch": "warn",  # path vs frontmatter type disagreement (okf-type-rename)
    "schema_shape_mismatch": "warn",  # declared shape ≠ file_pattern's implied shape (D-2); authoring error
    # A link field is the ontology saying "this is an edge" (ADR 0038). A value that
    # cannot be read as a link is no edge at all; a link to a kind the field does not
    # take is a wrong edge. Both are refused. A bare name is not: it is how an agent
    # names a target, and the write resolves it (links-as-values D3). A link to nothing
    # yet is not either: a forward reference is how notes get written.
    "link_format": "block",
    "link_target": "block",
    # A field limited to another field's values (an ask's answer to its options) holds
    # something else: the write is answering a question that was not asked. Block.
    "not_an_option": "block",
    # A set holds each member once (sets-and-nested-links): a second copy of a link is a
    # second edge to one entity, and `remove` would have to be sent twice. Block.
    "duplicate_member": "block",
    # A key the kind does not declare looks like data the ontology supports, and is not
    # (strict-kind-fields). Free-form data has a declared home: `extra`. Block.
    "undeclared_field": "block",
    # A value the field's enum does not list (ontology-v2 D9). `status` is named apart
    # because readers filter on it: an undeclared status makes "what is open" lie.
    "invalid_status": "block",
    "invalid_value": "block",
    # A string longer than the field's `max_length`: the limit is the kind saying so. Block.
    "too_long": "block",
    # A kind's condition names a body section the entity must hold (an experiment's
    # Outcomes before it runs). Block: the condition IS the kind saying so.
    "missing_section": "block",
    # A value a verb write sends that does not fit its field, and a link value naming
    # nothing that can be found (write-values-fit-their-field). Only `validate_input` and
    # the write's link resolution produce them, over what the write sends — never a pass
    # over a whole file, so a file written before the rule still reads, indexes and gates.
    "wrong_type": "block",
    "link_not_found": "block",
    # Content rules (content-homes D3, ADR 0052): each is checked before a write lands and refused
    # with its fix; the doctor runs the same rule over files that arrived without a write.
    "title_markup": "block",
    "path_link": "block",
    "link_label_mismatch": "block",
    "known_key_in_extra": "block",
    # One kind, one parent, one title: a second is the first written twice (`find` before creating).
    "duplicate_entity": "block",
    # The same long body under two entities of a kind: a template body is no crime. Advice only.
    "duplicate_body": "warn",
    "duplicate_alias": "block",  # an alias or handle a second entity in the scope already answers to (ADR 0050)
    # An alias or handle that hides one in a scope around it: a write refuses it unless the entity lists the
    # name in `shadows` (explicit `block` at write, ADR 0072); an entity already holding one is a counted
    # work-down item for the doctor. Info.
    "shadowed_name": "info",
    # A supplied id that is not what the kind's `id.type` says an id is (ADR 0050).
    "invalid_id": "block",
    # A write names a field of a plugin the vault no longer has (ADR 0042 item 11): its fields are
    # kept, and nothing validates new data for them. Block.
    "plugin_not_installed": "block",
    # A list names an item field the vault already types another way: one name, one type. Block.
    "field_type_clash": "block",
    # A `standalone` value holding a pronoun or a relative date (ADR 0055). A write refuses a new observation title
    # that has one; any other kind's value, and the old titles, are a counted work-down row (ADR 0072).
    "unresolved_deictic": "info",
    # Same speaker, near-identical title, nothing linking the two (ADR 0055): advice; the server never merges.
    "near_duplicate": "warn",
    # An entity that says its source is lost (ADR 0062): listed by the doctor as a count to work down. Info.
    "source_lost": "info",
    "source_unpicked": "info",  # a source_lost naming candidate records: pick one into derived_from (a2kay-6x01.30)
    # A cited transcript or written projection with no excerpt, and a quote its text lacks (ADR 0065): advice; never a refusal.
    # The write refuses a new gap on a conversation (`no_excerpt` is the escape); the old ones are a counted work-down list (ADR 0072).
    "excerpt_missing": "info",
    "quote_not_found": "warn",
    # Only record is a doc under the observation's own research, strength above reported (a2kay-ba8o.16): advice.
    "circular_evidence": "warn",
    # A page's stage belongs to another project (ADR 0083): the stage says where the work happened, so it is refused.
    # A page dated outside its stage's range is advice: the range may be the one that is wrong.
    "stage_not_of_project": "block",
    "outside_stage_range": "info",
    # A body or text field naming a file on the writer's machine outside the vault (a2kay-ba8o.22): advice, never a refusal.
    "local_path_outside_vault": "warn",
    # The doctor's structural gap check (a2kay-g0wf.2): places to look, counted as work-down, never a refusal.
    "gap_unsupported": "info",
    "gap_stale_evidence": "info",
    "gap_conflict": "info",
    "gap_cites_done": "info",
    # A call or meeting without the chat it was in (ADR 0065): a thread is optional for it, so the old ones are a counted
    # work-down list, as is a thread written `unknown` (ADR 0072). A chat or an email without one is `required_field`.
    "thread_missing": "info",
    # The migration's stamp (ADR 0065 item 7): the judgements to work down, apart from the reasons written by hand. Info.
    "provenance_predates": "info",
    "expired": "warn",  # a fact past its `expires` date: reported, never rewritten
    "waiting_link": "warn",  # a link field naming no entity yet, listed by the doctor so a name that never binds is seen
    "job_kinds_missing": "info",  # a job waits for a kind the vault does not register: the vault is valid
    "model_budget_exhausted": "warn",  # operator must explicitly budget a model job before it can complete
    "unbound_link": "warn",  # the write's own word for a link kept waiting (ADR 0052 item 5)
    "novelty_unchecked": "warn",  # the novelty check ran on title words only, the search index being cold
    "composition_unknown_type": "warn",  # a schema composes a kind that is not registered (ADR 0027 D-5)
    "pattern_cardinality_mismatch": "warn",  # a schema's file_pattern and cardinality disagree (ADR 0027 D-6)
    # A first name in a person-names field that several persons answer to (ADR 0076): the writer means one of them, and a
    # task or a quote filed under the wrong Quinn is the silent error this kind of record exists to prevent. Block.
    "ambiguous_name": "block",
    # A track label (me, others, S1) nobody has matched to a person (ADR 0076): the recorder cannot know, so the write lands with advice.
    "unmatched_speaker": "warn",
    # A project tag nothing in the call backs (a2kay-ba8o.35): the bulk pass that tagged 107 calls wrongly left no trace,
    # and the owner may know what the call never says, so the write lands with advice and the doctor lists the rest.
    # Info: the rule reads names only, and calls name their project in words it cannot know ("AoC", a misheard client).
    "project_without_evidence": "info",
}


ALWAYS_BLOCK: frozenset[CheckName] = frozenset({"frontmatter_parse"})


# Checks that block at the GATE (the ratchet over the baseline) while staying
# warn-severity at write time — a write asks "may this document exist", a gate
# asks "may this enter the KB".
#
# Empty since 2026-09-18, and kept as the place where such a check would go.
# `broken_ref` was its only member: a dangling `[[link]]` was writable but not
# committable, on the reasoning that zero broken refs was the bar for the KB.
# That reading is superseded by what a body link IS. Frontmatter is the typed
# row and the body is a text column, so a `[[link]]` in prose is a MENTION, and
# a store does not enforce a foreign key on free text. Blocking on one also made
# an imported vault unusable — a migrated Obsidian vault is largely links to
# notes that were never migrated. Dangling mentions are still reported by
# `validate_vault` and `graph.broken_refs()`, with position and suggestions.
GATE_BLOCK: frozenset[CheckName] = frozenset()


def severity_for(check: CheckName, schema: EntityType | None) -> Severity:
    if check in ALWAYS_BLOCK:
        return "block"
    if schema and check in schema.validation_overrides:
        return schema.validation_overrides[check]
    return DEFAULT_SEVERITY[check]


def is_condition_one_of(finding: Finding) -> bool:
    """A kind's ``require_one_of`` condition unmet (``missing:one of a, b (required when …)``): an escape-style rule,
    so a stored entity that already breaks it is not refused for it by an update that leaves it alone (ADR 0072)."""
    return finding.check == "required_field" and finding.reason.startswith("missing:one of") and "(required when" in finding.reason


def blocks_at_write(finding: Finding, type_: str) -> bool:
    """Whether a finding the doctor only counts refuses a write that brings it (ADR 0072): a judgement citing a
    conversation it does not excerpt, and an observation's title that leans on where it was said."""
    if finding.check == "excerpt_missing":
        return str((finding.facts or {}).get("record", "")).startswith("conversation/")
    return finding.check == "unresolved_deictic" and type_ == "observation"


def _aggregate_severity(*severities: Severity | None) -> Severity | None:
    """`block` wins; then `warn`; else None."""
    if any(s == "block" for s in severities):
        return "block"
    if any(s == "warn" for s in severities):
        return "warn"
    return None

"""The base every ontology model shares, and the closed vocabularies of severities, checks and body policies."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class Spec(BaseModel):
    """Base for every ontology model: frozen, alias-aware, and empty-pruning.

    - ``frozen`` — a schema is read by the indexer, validation and every write path;
      a mutation from one of them would be invisible to the others.
    - ``extra="ignore"`` — a key the vault's YAML carries and this version does not
      understand is dropped, not raised. The meta-schema is the gate that *reports*
      an unrecognized shape; the reader's job is to keep walking (AGENTS.md §2).

    Pruning is spelled per model rather than inherited from `lean_wire.PruneEmpty`,
    because pydantic allows one ``model_serializer`` per class and ``FieldSpec``
    needs its own to drop an inline kind's expansion. `prune_dict` is the shared
    policy either way: ``None``/``""``/``[]``/``{}`` are absent, ``0``/``False`` are
    present values that happen to be falsy.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")


Severity = Literal["info", "warn", "block"]


CheckName = Literal[
    "required_field",
    "body_policy",
    "type_coerce",
    "broken_ref",
    "schema_drift",
    "frontmatter_parse",
    "id_written_twice",
    "unplaced_file",
    "relation_as_field",
    "type_mismatch",
    "schema_shape_mismatch",
    "link_format",
    "link_target",
    "not_an_option",
    "duplicate_member",
    "undeclared_field",
    "invalid_status",
    "invalid_value",
    "missing_section",
    # What a verb write sends that does not fit its field (write-values-fit-their-field):
    # the write-input check only, never a finding over a whole file.
    "wrong_type",
    "link_not_found",
    # Content rules (content-homes D3, ADR 0052): refused at write, reported by the doctor.
    "title_markup",
    "path_link",
    "link_label_mismatch",
    "duplicate_entity",
    "duplicate_alias",
    "shadowed_name",
    "known_key_in_extra",
    "duplicate_body",
    "invalid_id",
    # A ``string`` field holds more characters than its ``max_length`` (ADR 0091).
    "too_long",
    "plugin_not_installed",
    # A list declares an item field whose name the vault already types otherwise (ADR 0042 item 14).
    "field_type_clash",
    # A `standalone` field leans on its context: a pronoun or a relative date (ADR 0055); see ADR 0072 for what a write refuses.
    "unresolved_deictic",
    # A body holds a backslash before a quote outside code: an escape the writer's encoder meant to eat. Advice.
    # Two entities of a kind that declares `novelty` say one thing: same speaker, near-identical title (ADR 0055).
    "near_duplicate",
    # An entity says honestly that its source is lost (ADR 0062): a count the owner works down. Info.
    "source_lost",
    # A source_lost that names records the source may be (a2kay-6x01.30): a source to pick, listed apart from the lost. Info.
    "source_unpicked",
    # An excerpt's record has text to point at and the entity names no passage of it; a quote the text lacks (ADR 0065). Advice.
    "excerpt_missing",
    "quote_not_found",
    # An observation above `reported` whose only record is a doc under its own research: the claim vouches for itself. Advice.
    "circular_evidence",
    # A page's `stage` is a stage of another project (ADR 0083): refused at write. Its date outside its stage's range is advice.
    "stage_not_of_project",
    "outside_stage_range",
    # A body or a text field names a file on this machine outside the vault: the reader cannot follow it. Advice.
    "local_path_outside_vault",
    # The doctor's structural gap check (a2kay-g0wf.2): a statement that claims more than it shows, one whose cited
    # record changed after it, two live assessments that contradict each other. Info; no model, no refusal.
    "gap_unsupported",
    "gap_stale_evidence",
    "gap_conflict",
    # A statement rests on an assessment that is retired or refuted (a2kay-wkex). Info.
    "gap_cites_done",
    # A field a kind recommends while a condition holds is not there (ADR 0065): advice.
    "thread_missing",
    # The reason the format 7 migration stamped on a judgement that predates provenance fields (ADR 0065): its own count. Info.
    "provenance_predates",
    # Doctor and write findings made outside the content engines, declared so one table sets every tier (ADR 0052).
    "expired",
    "waiting_link",
    "job_kinds_missing",
    "model_budget_exhausted",
    "unbound_link",
    "novelty_unchecked",
    "composition_unknown_type",
    "pattern_cardinality_mismatch",
    # A person named by a first name more than one person answers to, in a field that holds person names (ADR 0076): refused at write.
    "ambiguous_name",
    # A list of who-is-who items (a conversation's speakers) holds a label with no person matched to it (ADR 0076): advice.
    "unmatched_speaker",
    # A call names a project its calendar title, transcript, people and attribution rows never back (a2kay-ba8o.35): advice.
    "project_without_evidence",
]


#: What a type's markdown body is FOR. a2kay's rows are markdown files —
#: frontmatter is the typed row, the body a text column — and until a type says
#: what that column means for it, nothing can be checked. See :attr:`EntityType.body_policy`.
BodyPolicy = Literal["optional", "expected", "none"]

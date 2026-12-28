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
    "wrong_type",
    "link_not_found",
    "title_markup",
    "path_link",
    "link_label_mismatch",
    "duplicate_entity",
    "duplicate_alias",
    "shadowed_name",
    "known_key_in_extra",
    "duplicate_body",
    "invalid_id",
    "too_long",
    "plugin_not_installed",
    "field_type_clash",
    "unresolved_deictic",
    "near_duplicate",
    "source_lost",
    "source_unpicked",
    "excerpt_missing",
    "quote_not_found",
    "circular_evidence",
    "stage_not_of_project",
    "outside_stage_range",
    "local_path_outside_vault",
    "gap_unsupported",
    "gap_stale_evidence",
    "gap_conflict",
    "gap_cites_done",
    "thread_missing",
    "provenance_predates",
    "expired",
    "waiting_link",
    "job_kinds_missing",
    "model_budget_exhausted",
    "unbound_link",
    "novelty_unchecked",
    "composition_unknown_type",
    "pattern_cardinality_mismatch",
    "ambiguous_name",
    "unmatched_speaker",
    "project_without_evidence",
]


BodyPolicy = Literal["optional", "expected", "none"]

"""Content rules — how an entity reads, beyond its fields fitting its kind (content-homes D3, ADR 0052).

A vault can satisfy every field rule and still read badly: a title that holds link markup, a body
that links a file path the graph cannot see, a link whose label names a different entity, a fact
parked in ``extra`` beside the declared field that should hold it, two entities that are one, two
entities answering to one alias. Each rule is stated here once and run in two
places: before a write lands (refused, with the fix) and by the doctor over files that arrived
without a write (a hand edit, a pull, a migration). No kind is named here, and a code span or
fenced block is never read as a link.

Two halves:

- :func:`entity_findings` — one entity against the rules, reading the names of what it links
  through a :class:`NameIndex`: the store's at write time, :class:`EntityNames` in the doctor.
  ``ValidationService.validate_entity`` runs it, so a write and the doctor cannot disagree.
- :func:`content_findings` — the doctor's cross-entity pass: the same title twice under one
  parent, the same long body twice, an alias or handle twice in a scope, a name that hides one
  around it. A write checks the first and third against the index for what it adds
  (:func:`twin_findings`, :func:`alias_clashes`); the second is advice and the fourth is the
  doctor's alone.

:func:`duplicate_groups` and :func:`path_links` are shared with the content lift, which
proposes survivors and rewrites links from the same findings.
"""

from __future__ import annotations

from a2kay.services.content_checks.doctor import (
    MIN_DUPLICATE_BODY,
    NEAR_DUPLICATE,
    ContentFinding,
    body_digest,
    content_findings,
    duplicate_groups,
    name_findings,
    near_duplicate_reason,
    near_duplicates,
    sources_lost,
    title_overlap,
)
from a2kay.services.content_checks.entity_rules import entity_findings, extra_known_keys
from a2kay.services.content_checks.name_rules import alias_clashes, intended_shadows, shadow_clashes, stranded_labels, twin_findings
from a2kay.services.content_checks.names import (
    EntityNames,
    handle_label,
    link_anchors,
    name_keys,
    names_of,
    normalized_title,
    short_ref,
)
from a2kay.services.content_checks.text_findings import PathLink, local_paths, path_links, plain_quotes

__all__ = [
    "MIN_DUPLICATE_BODY",
    "NEAR_DUPLICATE",
    "ContentFinding",
    "EntityNames",
    "PathLink",
    "alias_clashes",
    "body_digest",
    "content_findings",
    "duplicate_groups",
    "entity_findings",
    "extra_known_keys",
    "handle_label",
    "intended_shadows",
    "link_anchors",
    "local_paths",
    "name_findings",
    "name_keys",
    "names_of",
    "near_duplicate_reason",
    "near_duplicates",
    "normalized_title",
    "path_links",
    "plain_quotes",
    "shadow_clashes",
    "short_ref",
    "sources_lost",
    "stranded_labels",
    "title_overlap",
    "twin_findings",
]

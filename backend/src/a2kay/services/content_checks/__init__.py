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

"""Discovery section assemblers for `meta.intro` (ADR 0015).

Each assembler is a pure function over the already-DI'd stores; it reads
existing sources only (never mutates) and returns one typed section model. The
MetaRouter orchestrates which sections to build and applies the token tier; the
assemblers own the source-mapping and graceful degradation.

Token tiers (progressive disclosure): prose sections honour ``prose_chars`` —
L0 keeps the whole paragraphs and rules that fit ``_L0_PROSE_CHARS``, never half of one, and
says how many it left out; L1 passes the full body. List
sections honour ``max_entities`` and report ``shown``/``total`` so a truncated
L0 manifest still tells the agent more exists.
"""

from __future__ import annotations

from a2kay.services.discovery.sections.kind_rules import ESCAPE_FIELDS, field_definition, must_lines, required_when
from a2kay.services.discovery.sections.kinds import kind_contract, kind_structure
from a2kay.services.discovery.sections.menu import (
    asks_section,
    catalogue_section,
    groups_section,
    ontology_section,
    skills_section,
    stats_section,
    unindexed_files,
)
from a2kay.services.discovery.sections.owner import constitution_section, copilot_section, profile_suggestion, user_section
from a2kay.services.discovery.sections.pitch import PITCH_MAX, connect_pitch

__all__ = [
    "ESCAPE_FIELDS",
    "PITCH_MAX",
    "asks_section",
    "catalogue_section",
    "connect_pitch",
    "constitution_section",
    "copilot_section",
    "field_definition",
    "groups_section",
    "kind_contract",
    "kind_structure",
    "must_lines",
    "ontology_section",
    "profile_suggestion",
    "required_when",
    "skills_section",
    "stats_section",
    "unindexed_files",
    "user_section",
]

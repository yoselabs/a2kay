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

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.services.entity.store import (
    refuse_blocked,
)
from a2kay.services.findings import Finding
from a2kay.services.validation import ValidationResult
from a2kay.vaultfiles.identity import type_of
from a2kay.vaultfiles.render import render_identity, render_stamps

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.files.placement import EntityPlacement
    from a2kay.services.ontology_store import OntologyStore


def emit_companions(
    placement: EntityPlacement, ontology: OntologyStore, vault: Path, schema: EntityType, *, parent_dir: Path, now: datetime
) -> list[str]:
    emitted: list[str] = []
    parent_path_rel = str(parent_dir.relative_to(vault))
    for companion_type in schema.companion_kinds():
        comp_schema = ontology.schemas.get(companion_type)
        if comp_schema is None:
            continue
        comp_path = placement.path_for(
            comp_schema,
            {"parent_path": parent_path_rel, "id": parent_dir.name, "slug": parent_dir.name},
        )
        if comp_path.exists():
            continue
        comp_doc = Document(frontmatter={}, body="")
        render_identity(comp_doc.frontmatter, schema=comp_schema, type_=companion_type, id_=parent_dir.name)
        render_stamps(comp_doc.frontmatter, created=now, updated=now)
        frontmatter_io.write(comp_path, comp_doc)
        emitted.append(placement.rel(comp_path))
    return emitted


def rewrite_declared_type(placement: EntityPlacement, ontology: OntologyStore, new_path: Path) -> None:
    if not new_path.is_file():
        return
    rel = placement.rel(new_path)
    try:
        doc = frontmatter_io.read(new_path)
    except frontmatter_io.FrontmatterError:
        return
    fm_without_hint = {k: v for k, v in doc.frontmatter.items() if k != "type"}
    identified = type_of(rel, fm_without_hint, ontology.schemas)
    if identified is None or doc.frontmatter.get("type") == identified:
        return
    frontmatter_io.write(new_path, doc.with_frontmatter({**doc.frontmatter, "type": identified}))


def refuse_unplaceable_month(schema: EntityType, args: Mapping[str, object]) -> None:
    if "yyyy" in args or not schema.time_fields or "yyyy" not in schema.placement.placeholders:
        return
    name = schema.time_fields[0]
    finding = Finding("required_field", f"missing:{name} (a {schema.name} is filed under the month it happened)", field=name)
    refuse_blocked(ValidationResult(severity="block", errors=(finding,)))

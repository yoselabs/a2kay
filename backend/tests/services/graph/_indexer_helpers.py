from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from tests._helpers import statements_field

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph.store import GraphStore


def _keys(store: GraphStore, uri: str) -> list[str]:
    return [r[0] for r in store.connection().execute("SELECT key FROM node_key WHERE node_uri = ? ORDER BY key", [uri]).fetchall()]


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            id=IdSpec(type="number"),
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        ),
        "timeline": EntityType(
            id=IdSpec(type="given"),
            name="timeline",
            file_pattern="{parent_path}/timeline.md",
            shape="leaf",
            parents=("project",),
        ),
        "decision": EntityType(
            id=IdSpec(type="number"),
            name="decision",
            file_pattern="{parent_path}/decisions/{id:04}-{slug}.md",
            shape="leaf",
            parents=("project",),
        ),
        "note": EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
        ),
    }


def _write(path: Path, frontmatter: str, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


def _reify_schemas() -> dict[str, EntityType]:
    schemas = _schemas()
    schemas["org"] = EntityType(
        id=IdSpec(type="number"),
        name="org",
        file_pattern="Orgs/{id}-{slug}/README.md",
        shape="container",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title"), statements_field()),
    )
    schemas["doc"] = EntityType(
        id=IdSpec(type="slug"),
        name="doc",
        file_pattern="Docs/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="documented"),),
    )
    schemas["source"] = EntityType(
        id=IdSpec(type="slug"),
        name="source",
        file_pattern="Sources/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="corroborated"),),
    )
    return schemas


def _relation_schemas() -> dict[str, EntityType]:
    schemas = _schemas()
    schemas["person"] = EntityType(
        id=IdSpec(type="slug"),
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="link[org]"),),
    )
    schemas["org"] = EntityType(id=IdSpec(type="slug"), name="org", file_pattern="Orgs/{slug}.md", shape="leaf")
    return schemas

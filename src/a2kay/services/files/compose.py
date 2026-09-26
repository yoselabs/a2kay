"""Composing a new entity's document from its template, its caller, and the clock.

Internal to :class:`~a2kay.services.entity_store.EntityStore`; not part of its interface.

Works in :class:`~a2kay.core.frontmatter_io.Document`, never in
:class:`~a2kay.core.entity.Entity`, and that is deliberate: a template is a file a human
wrote, comments included, and the composed document inherits them so a comment written
once in a template reaches every entity made from it. Pydantic rebuilds the mapping it
validates, so routing composition through ``Entity`` would strip exactly what templates
exist to carry.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document

if TYPE_CHECKING:
    from a2kay.core.schema import EntityType
    from a2kay.services.ontology_store import OntologyStore

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def render(text: str, context: dict[str, Any]) -> str:
    """Substitute ``{{ key }}`` placeholders from ``context`` (unknown → blank)."""
    return _PLACEHOLDER_RE.sub(lambda m: str(context.get(m.group(1), "")), text)


def is_unresolved_placeholder(value: Any) -> bool:
    """True when ``value`` is a string still carrying a ``{{ key }}`` placeholder.

    A template writes its own placeholder as a field value (``title: "{{ title }}"``).
    Such a value must never seed the render context for its own key, or the field
    renders to its own literal text instead of to what the caller supplied.
    """
    return isinstance(value, str) and _PLACEHOLDER_RE.search(value) is not None


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


#: Packaged templates of the core kinds (ADR 0037).
_CORE_TEMPLATES = Path(str(files("a2kay.bootstrap"))) / "core" / "templates"


class EntityComposer:
    """Turns a create's arguments into the document that will be written."""

    def __init__(self, vault: Path | None, ontology: OntologyStore) -> None:
        self._vault = vault
        self._ontology = ontology

    def load_template(self, schema: EntityType) -> Document | None:
        """The template document for ``schema``, or ``None``.

        ``None`` vault means there is no template tree to read — the in-memory adapter
        supplies its templates directly and overrides this.
        """
        if self._vault is None or not schema.template:
            return None
        tpl_path = self._vault / ".a2kay" / "templates" / schema.template
        if tpl_path.exists():
            return frontmatter_io.read(tpl_path)
        # A core kind (ADR 0037) exists on every vault, so its template must too: a vault
        # installed with no pack, or one that deleted the file, still gets the packaged one.
        packaged = _CORE_TEMPLATES / schema.template
        return frontmatter_io.read(packaged) if packaged.exists() else None

    def compose(
        self,
        schema: EntityType,
        *,
        type_: str,
        id_: str,
        frontmatter: dict[str, Any],
        body: str | None,
        params: dict[str, Any],
    ) -> Document:
        template = self.load_template(schema)
        base_fm = dict(template.frontmatter) if template else {}
        base_body = template.body if template else ""
        merged_fm = {**base_fm, **frontmatter}
        merged_fm["type"] = type_
        # The id is written once (ADR 0036). A kind whose name has an `{id}` slot holds
        # its id there, so frontmatter carries none — a template's `id:` line included,
        # or the two copies would be free to drift (11 of 283 had, in the real vault).
        # Any other kind's frontmatter is the only place its id exists.
        if "id" in schema.placement.placeholders:
            merged_fm.pop("id", None)
        else:
            merged_fm["id"] = id_  # authoritative — overrides any template placeholder
        # System-managed lifecycle timestamps (entity-crud): stamp on create. Respect an
        # incoming `created` (migration seeds real provenance from the source); `updated`
        # is always "now". These are authored only here + on update, never hand-edited.
        # Stamped before the render so a template's `{{ now }}` resolves to this same
        # instant rather than to blank.
        stamp = now_iso()
        # A template field whose value is its own placeholder (`title: "{{ title }}"`)
        # must not seed the context: it would render to its own literal text, and the
        # required-field check accepts that, because `{{ title }}` is a non-empty
        # string. Dropping it leaves the key unresolved, so it blanks unless the caller
        # or a verb param supplies a real value. `params` carries the verb's own
        # arguments (`parent`), which the caller never repeats in `frontmatter`.
        context: dict[str, Any] = {k: v for k, v in merged_fm.items() if not is_unresolved_placeholder(v)}
        context["slug"] = id_
        context["id"] = id_  # a body can still say `# P{{ id }}` when frontmatter holds no id
        context["now"] = stamp
        context.update({k: v for k, v in params.items() if v is not None})
        merged_fm = {k: render(v, context) if isinstance(v, str) else v for k, v in merged_fm.items()}
        merged_fm["created"] = merged_fm.get("created") or stamp
        merged_fm["updated"] = stamp
        # Expose the resolved timestamps to the BODY render context (entity-crud): a
        # companion template's body (e.g. timeline's `{{ created }}` seed) is composed
        # at the same instant as its container, so it can resolve the same stamp — the
        # frontmatter-field context above predates the stamp and must not be reused.
        body_context = {**context, "created": merged_fm["created"], "updated": merged_fm["updated"]}
        rendered_body = render(base_body if body is None else body, body_context)
        # Through the template document, so a comment a human wrote in a template
        # reaches every entity made from it — which is why it was written there.
        return (template or Document(frontmatter={}, body="")).with_frontmatter(merged_fm, body=rendered_body)

    def companion_types(self, schema: EntityType) -> list[str]:
        """Types to auto-emit on create (depth-1 cap, ADR 0012 / ADR 0027 D-3).

        Derived from composition: every required (min>=1) card-1 child type that ships a
        template is auto-emitted. An explicit ``on_create_emit`` list is honored first
        (override) and the derivation only appends companions not already listed — so a
        type naming a companion explicitly never emits it twice.
        """
        types = list(schema.on_create_emit)
        for child_type, (mn, mx, _rel) in schema.composition().items():
            if mn >= 1 and mx == 1 and child_type not in types:
                comp_schema = self._ontology.schemas.get(child_type)
                if comp_schema is not None and comp_schema.template:
                    types.append(child_type)
        return types


__all__ = ["EntityComposer", "is_unresolved_placeholder", "now_iso", "render"]

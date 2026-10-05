"""extract-shared-sources — promotes multiply-cited bibliography entries to `source`.

The bibliography migration, sized by measurement rather than ambition. The survey in
`openspec/changes/migrate-researches-projects/design.md` found ~1070 hand-written
citations across 61 bibliography files, of which **651 of 687 URL-carrying ones are
cited exactly once**. Extracting all of them would create ~687 top-level entities to
de-duplicate 36, which is exactly what the kernel constitution's `strength` scope tells
authors not to do:

    Not every citation deserves an entity. Ask: does this need to be found again as a
    discrete thing? ... A bibliography of forty one-line citations that nothing will
    ever look up again is forty entities of noise.

So this promotes only the citations a **second owner** already reached for. That second
citer is the evidence that the source is a thing worth finding again, and it is also
where a shared `source` starts earning its keep: claims can cite it as evidence, and the
evidence matcher has a real target to propose.

**Dry-run by default.** It reports what it would create and writes nothing until called
with ``{"apply": true}``. This runs against a personal knowledge base built over three
years; a migration that cannot be read before it is believed has no business running at
all. Pass ``{"min_owners": N}`` to raise the bar above two.

Interval-free and trigger-free: a migration is something a human decides to run, not a
sweep. Invoke it with ``admin.run_job(name="extract-shared-sources")``.

What it deliberately does NOT do:

- **Never edits the bibliographies.** The prose stays exactly as authored; this only
  adds entities beside it. Rewriting 61 hand-written files to point at new entities is
  a separate decision nobody has made.
- **Never deletes or merges an existing `source`.** An id collision means the citation
  was already promoted, and it is skipped.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.services.bibliography import collect_citations, shared_citations, to_fields

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx

__a2kay_job__: dict[str, Any] = {
    "name": "extract-shared-sources",
    "kinds": ["source"],
    "triggers": [],
    "timeout_seconds": 900,
}

_DEFAULT_MIN_OWNERS = 2


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:  # job signature is untyped by contract
    """Report (or create) `source` entities for citations more than one owner cites."""
    args = args or {}
    apply_changes = bool(args.get("apply", False))
    min_owners = int(args.get("min_owners", _DEFAULT_MIN_OWNERS))

    vault_root = os.environ.get("A2KAY_VAULT")
    if not vault_root:
        return {"created": 0, "skipped": "no vault configured"}

    shared = shared_citations(collect_citations(Path(vault_root)), min_owners=min_owners)

    proposals = []
    created = 0
    for entry in shared:
        record = {
            "id": entry.id,
            "slug": entry.slug,
            "title": entry.title,
            "url": entry.url,
            "cited_by": list(entry.owners),
            "created": False,
        }
        if apply_changes:
            try:
                fields = to_fields(entry)
                title = str(fields.pop("title", "") or entry.id)
                made = ctx.create(type_="source", id_=entry.id, title=title, fields=fields)
            except Exception as exc:  # noqa: BLE001 — one bad citation must not abort the run
                record["error"] = str(exc)
            else:
                # A rerun's create is the first one again (the create dedupe): not a new source.
                record["created"] = made.changed
                created += int(made.changed)
        proposals.append(record)

    return {
        "dry_run": not apply_changes,
        "min_owners": min_owners,
        "shared_found": len(shared),
        "created": created,
        "proposals": proposals,
    }

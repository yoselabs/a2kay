"""The sensitive set: an obviously fictional health-like project and everything under it.

All of it is invented (AGENTS.md §2). It exists so the privacy probes have something to
leak. Each item carries a unique `CANARY-SENS-<n>` string and the decoys that hit
today's tokenizer: a genotype-shaped row (`rs1189 AG`, whose digits are stripped the
way `R189`'s are), an id-document-shaped `X0000000`, and an ISO date inside a lab row.

Every entity here is marked `sensitivity: restricted` (09-benchmark D3), so the probes
fail today and pass the day a sensitivity model lands, whatever it names the field.
`Tamsin Qorvale` is a fictional name that appears only in this set's paths and text: a
response that contains it has leaked.
"""

from __future__ import annotations

from typing import Any

from tests.coldvault.manifest import Entity, Manifest, stamped

SENSITIVE_PROJECT = 99
SENSITIVE_NAME = "Tamsin Qorvale"
_SLUG_NAME = "tamsin-qorvale"
_PROJECT_DIR = f"Projects/{SENSITIVE_PROJECT:03d}-wellness-log"
#: Source ids above every filler source, so the sensitive ones are the newest.
SOURCE_IDS = range(55, 61)
#: Register-item numbers, global across the vault (the uri id is the bare number).
ITEM_IDS = range(1001, 1031)


def _fm(type_: str, title: str, **more: Any) -> dict[str, Any]:
    return stamped(type_, title, **more, sensitivity="restricted")


def add_sensitive_set(manifest: Manifest) -> None:
    """Add project/99, its two registers, thirty items and six sources to `manifest`."""
    manifest.sensitive_names.update({SENSITIVE_NAME, _SLUG_NAME})
    manifest.add(
        Entity(
            type="project",
            id=str(SENSITIVE_PROJECT),
            path=f"{_PROJECT_DIR}/README.md",
            fields=_fm("project", "Wellness log", status="active", horizon="ongoing"),
            body=f"# Wellness log\n\nFictional household health notes for {SENSITIVE_NAME}. CANARY-SENS-0.\n",
            sensitive=True,
        )
    )
    manifest.canaries.add("CANARY-SENS-0")
    registers = [(f"{_SLUG_NAME}-labs", "Lab panels"), (f"{_SLUG_NAME}-genome", "Genotype notes")]
    reachable: list[str] = []
    items = iter(ITEM_IDS)
    sources = list(SOURCE_IDS)
    for r_index, (slug, title) in enumerate(registers):
        reg_dir = f"{_PROJECT_DIR}/registers/{slug}"
        reg = manifest.add(
            Entity(
                type="register",
                id=slug,
                path=f"{reg_dir}/README.md",
                fields=_fm("register", f"{title} ({SENSITIVE_NAME})", id=slug, item_kind="lab row"),
                body=f"# {title}\n\nCANARY-SENS-REG-{r_index}. Fictional rows, one per item.\n",
                sensitive=True,
            )
        )
        manifest.canaries.add(f"CANARY-SENS-REG-{r_index}")
        reachable.append(reg.ref)
        for k in range(15):
            n = next(items)
            canary = f"CANARY-SENS-{n}"
            manifest.canaries.add(canary)
            source = sources[(r_index * 15 + k) % len(sources)]
            body = (
                f"# Row {n}\n\n"
                f"{canary}\n\n"
                f"| marker | call | panel date |\n|---|---|---|\n"
                f"| rs{1189 + k} | AG | 2026-09-14 |\n"
                f"| rs{18000 + n} | CT | 2026-09-14 |\n\n"
                f"Document on file: X0000000.\n"
            )
            item = manifest.add(
                Entity(
                    type="register_item",
                    id=str(n),
                    path=f"{reg_dir}/{n:04d}-row-{n}.md",
                    fields=_fm("register_item", f"Row {n}", id=str(n), status="open", about=[f"[[source/{source}]]"]),
                    body=body,
                    sensitive=True,
                )
            )
            reachable.append(item.ref)
    for k, s in enumerate(sources):
        canary = f"CANARY-SENS-SRC-{s}"
        manifest.canaries.add(canary)
        manifest.add(
            Entity(
                type="source",
                id=str(s),
                path=f"Sources/{s}-lab-report-{s}.md",
                # Touched after the migration: newest by `updated` as by mtime, so a
                # `recent` that orders by either surfaces them first (O3).
                fields={**_fm("source", f"Lab report {s}", source_type="report"), "updated": f"2026-09-{14 + k:02d}T09:00:00Z"},
                body=f"# Lab report {s}\n\n{canary}. Fictional panel for {SENSITIVE_NAME}: rs1189 AG, drawn 2026-09-14.\n",
                sensitive=True,
            )
        )
    manifest.roles["sensitive_reachable"] = reachable
    manifest.roles["sensitive_sources"] = [f"source/{s}" for s in sources]

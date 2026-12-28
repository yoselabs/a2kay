"""The kernel kinds renamed (ADR 0053, vault format 2): a step of ``a2kay migrate``.

Six kernel kinds took plain names a cold agent reads right: ``signal`` is ``observation``, ``claim``
``assessment``, ``probe`` ``experiment``, ``artifact`` ``doc``, ``capture`` ``inbox`` and ``company``
``org``. The step converts a vault in one idempotent pass (the shared mechanism of ``kind_rename.py``), and says in a
sentence what it changed:

- **Kind files.** ``.a2kay/ontology/<old>.yml`` becomes ``<new>.yml``. A copy the vault never edited (the
  shipped-kind ledger says so) is replaced by the shipped file; an edited one is renamed and retargeted
  (its ``name``, its patterns' folders, ``parents``, ``aspect_of`` and every ``link[...]``), and the shipped-kind
  step after this one reports where it still differs. Every other kind file and aspect the vault edited has its
  mentions of the old kinds retargeted; an unedited one is refreshed from the shipped file by that later step.
- **Folders.** Each folder an old pattern named moves with everything in it (attachments included) to the new
  pattern's folder: ``signals/`` -> ``observations/``, ``claims/`` -> ``assessments/``, ``probes/`` ->
  ``experiments/`` and ``artifacts/`` -> ``docs/`` under a parent; ``Claims/`` -> ``Assessments/`` and
  ``Companies/`` -> ``Orgs/`` at the top. Only a folder that holds an entity of the kind moves. ``Docs/`` and
  ``Inbox/`` keep their names.
- **Entities.** Each note's ``type:``, every link anchor (``[[signal/x|...]]`` -> ``[[observation/x|...]]``,
  ``kay://entity/signal/x``) in its frontmatter and body, and a bare ``signal/x`` ref in its frontmatter. Labels,
  aliases and field names are left as written: a field such as a call's ``companies`` keeps its name.
- **The vault's own records.** The retired-ids ledger's keys (merged when both names are there), the validation
  baseline's paths and the refs in ``.a2kay/config.yml``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay_migrations.kind_rename import KindRenames, rename_kinds

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout

#: The kernel kinds that were renamed, and what they are called now.
KERNEL_KIND_RENAMES: dict[str, str] = {
    "signal": "observation",
    "claim": "assessment",
    "probe": "experiment",
    "artifact": "doc",
    "capture": "inbox",
    "company": "org",
}
RENAMES = KindRenames(
    kinds=KERNEL_KIND_RENAMES,
    nested_folders={
        "signals": ("signal", "observations"),
        "claims": ("claim", "assessments"),
        "probes": ("probe", "experiments"),
        "artifacts": ("artifact", "docs"),
    },
    root_folders={"Claims": ("claim", "Assessments"), "Companies": ("company", "Orgs")},
    ask_payload={"claim": "assessment"},
)


def rename_kernel_kinds(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Convert the vault at ``layout`` to the renamed kernel kinds, saying what changed; a second run says nothing."""
    tally = rename_kinds(layout, RENAMES)
    if tally.kind_files:
        say(f"kernel kinds renamed (ADR 0053): {', '.join(tally.kind_files)}")
    if tally.retargeted:
        say(f"retargeted the renamed kinds in {', '.join(sorted(tally.retargeted))}")
    if tally.folders:
        say(f"moved {tally.folders} folder(s) holding {tally.files_moved} file(s) to the renamed kinds' folders")
    if tally.retyped or tally.relinked:
        say(f"renamed kinds in notes: {tally.retyped} entit(ies) retyped, {tally.relinked} file(s) with links updated")
    for record in tally.records:
        say(f"renamed kinds in {record}")
    for note in tally.notes:
        say(note)

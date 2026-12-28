from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay_migrations.kind_rename import KindRenames, rename_kinds

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout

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

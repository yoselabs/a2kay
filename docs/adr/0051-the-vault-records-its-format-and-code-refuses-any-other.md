---
id: 0051
title: The vault records its format; a2kay refuses any format but its own
statement: The vault records one integer, its format; a2kay reads only its own, refuses a newer vault (update), migrates an older one automatically when the plan is lossless and refuses it when lossy or unrecorded (supervised a2kay migrate); a shape-changing migration bumps it.
concerns: [process]
status: accepted
decided_by: owner
updated: 2026-11-29
---

# 0051 — The vault records its format; a2kay refuses any format but its own

## Context

On 2026-10-16 a vault was migrated to the ADR 0050 shape and pushed from one machine. On the other machine launchd
restarted the old a2kay a minute after the owner quit it, and that server synced the migrated vault without noticing.
It wrote nothing, by luck. Nothing compared the vault's shape with the code's. ADR 0049 forbids a compatibility
path in core, so the answer cannot be a lenient reader: it has to be a refusal.

## Decision

1. **One integer, owned by core.** `VAULT_FORMAT` in `a2kay.core.vault.vault_format` is the on-disk shape this a2kay reads and
   writes. Format 1 is ADR 0050's. Bump it in the same change as any migration step that changes the shape (a kind's id, a
   folder, a file name, a field's type); a change that leaves old vaults readable does not bump it.
2. **The vault records it** in `.a2kay/vault-format.yml` (`format: N`), a file of its own: the shipped-kind ledger maps
   kind files to digests and is rewritten by other steps. `a2kay init` writes it for a new vault only; `a2kay migrate`
   writes it as its last step, so a run that failed earlier leaves the vault unstamped, and `--dry-run` reports
   `vault format X -> N`. Init never stamps an existing vault: one without the record is older, not current.
3. **Refusals, and the one automatic migration.** Equal proceeds. A vault with a recorded format **newer** than `VAULT_FORMAT`
   is refused: "this vault is in format N, written by a newer a2kay; this a2kay reads up to M - update a2kay and
   restart". **Older**: `serve` first fast-forwards the vault from its upstream (ff-only; upstream may already be at the
   code's format), then classifies the migration plan from its dry run (the plan runs on a copy; a deleted file, a
   removed frontmatter value that is not in the new file, or a changed note body makes it **lossy**, anything else
   **lossless**). A lossless plan on a clean tree with no conflict lock runs automatically at start, as `a2kay migrate`
   does (tag, one commit, push), and the next agent session is told. A **lossy** plan is never run automatically:
   "needs a supervised migration - run `a2kay migrate`", naming the lossy steps and files, and nothing is written. An
   **unrecorded** vault is refused the same way ("run `a2kay migrate`"). Opening the vault (`build_components`: `serve`
   and every verb) raises `VaultFormatError` on a refusal; `serve` also writes it into the history status file (state
   `format`, an alert), so `a2kay status`, `admin health` and the menu bar show it. `a2kay migrate` itself refuses a
   newer vault and never lowers a record. The deploy of ADR 0094 relies on this: a lossless bump needs no manual step
   after a merge.
4. **Sync stops before it writes.** After the fetch and before the merge, a sync reads `.a2kay/vault-format.yml` from the
   upstream; a newer format than `VAULT_FORMAT` ends the sync in state `format` with the alert, and nothing is merged,
   written or pushed. A vault whose own record is newer is not synced or pushed either.
5. **It is shown.** `a2kay status` prints the vault's format and the one this a2kay reads (and exits 1 on a mismatch, even
   with no server up); `admin health` carries `vault_format` and `code_format`.
6. **Updating the Mac** is `a2kay owner-update`, which after the restart checks that the server is ready (so the vault
   opened, in a format it reads) and runs the checkout's commit.

## Consequences

- An old server on a migrated vault stops loudly instead of syncing it; the owner sees why in `a2kay status`.
- A new migration step costs one more line: the bump. A migration that forgets it leaves old servers reading a changed vault.
- A clone of a pre-record vault must run `a2kay migrate` once.
- A deploy across a lossless bump ends green by itself; across a lossy one the server stays down and refuses until the
  owner runs `a2kay migrate` where they can read the dry run (ADR 0094).
- Rolling an image back across a bump needs the vault reverted first: revert the migration commit, then the older image
  reads it (`docs/shared-server.md`, "Upgrade and rollback").

## Rejected

- **A version inside `shipped-kinds.yml`.** That file is a digest ledger other steps rewrite.
- **Reading older formats in core.** ADR 0049.
- **Comparing the a2kay build identity with the vault.** The build count says nothing about whether the shape changed.

## History

- 2026-12-25: item 6 names `a2kay owner-update`, which replaces `tools/owner_install/update.sh`.
- 2026-11-29: item 3 amended (owner, epic a2kay-0fw0): an older vault was always refused; now a lossless plan migrates
  automatically at serve start and a lossy one is refused. Cause: the first auto-deploy (ADR 0094, 2026-11-28)
  restart-looped on a vault one bump behind.
- 2026-10-17: decided (owner request after the 2026-10-16 cutover).

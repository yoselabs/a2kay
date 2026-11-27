---
id: 0051
title: The vault records its format; a2kay refuses any format but its own
statement: The vault records one integer, its format; a2kay reads only its own, refuses a newer vault (update) and an older or unrecorded one (migrate); a shape-changing migration bumps it.
concerns: [process]
status: accepted
decided_by: owner
updated: 2026-10-17
---

# 0051 — The vault records its format; a2kay refuses any format but its own

## Context

On 2026-10-16 a vault was migrated to the ADR 0050 shape and pushed from one machine. On the other machine launchd
restarted the old a2kay a minute after the owner quit it, and that server synced the migrated vault without noticing.
It wrote nothing, by luck. Nothing compared the vault's shape with the code's. ADR 0049 forbids a compatibility
path in core, so the answer cannot be a lenient reader: it has to be a refusal.

## Decision

1. **One integer, owned by core.** `VAULT_FORMAT` in `a2kay.core.vault_format` is the on-disk shape this a2kay reads and
   writes. Format 1 is ADR 0050's. Bump it in the same change as any migration step that changes the shape (a kind's id, a
   folder, a file name, a field's type); a change that leaves old vaults readable does not bump it.
2. **The vault records it** in `.a2kay/vault-format.yml` (`format: N`), a file of its own: the shipped-kind ledger maps
   kind files to digests and is rewritten by other steps. `a2kay init` writes it for a new vault only; `a2kay migrate`
   writes it as its last step, so a run that failed earlier leaves the vault unstamped, and `--dry-run` reports
   `vault format X -> N`. Init never stamps an existing vault: one without the record is older, not current.
3. **Refusals.** Equal proceeds. A vault with a recorded format **newer** than `VAULT_FORMAT` is refused: "this vault is in
   format N, written by a newer a2kay; this a2kay reads up to M - update a2kay and restart". **Older**, or **no record**:
   "run `a2kay migrate`". Opening the vault (`build_components`: `serve` and every verb) raises `VaultFormatError`;
   `serve` also writes it into the history status file (state `format`, an alert), so `a2kay status`, `admin health` and
   the menu bar show it. `a2kay migrate` itself refuses a newer vault and never lowers a record.
4. **Sync stops before it writes.** After the fetch and before the merge, a sync reads `.a2kay/vault-format.yml` from the
   upstream; a newer format than `VAULT_FORMAT` ends the sync in state `format` with the alert, and nothing is merged,
   written or pushed. A vault whose own record is newer is not synced or pushed either.
5. **It is shown.** `a2kay status` prints the vault's format and the one this a2kay reads (and exits 1 on a mismatch, even
   with no server up); `admin health` carries `vault_format` and `code_format`.
6. **Updating the Mac** is `tools/owner_install/update.sh`, which after the restart checks that the server answers and that
   it runs the checkout's commit and a vault format it reads.

## Consequences

- An old server on a migrated vault stops loudly instead of syncing it; the owner sees why in `a2kay status`.
- A new migration step costs one more line: the bump. A migration that forgets it leaves old servers reading a changed vault.
- A clone of a pre-record vault must run `a2kay migrate` once.

## Rejected

- **A version inside `shipped-kinds.yml`.** That file is a digest ledger other steps rewrite.
- **Reading older formats in core.** ADR 0049.
- **Comparing the a2kay build identity with the vault.** The build count says nothing about whether the shape changed.

## History

- 2026-10-17: decided (owner request after the 2026-10-16 cutover).

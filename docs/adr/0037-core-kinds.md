# ADR 0037 — Core kinds: what the engine names, it ships

**Date:** 2026-09-27
**Status:** Accepted (Alex, architecture grilling session, candidate 2). §2 amended by ADR 0038: `statement` is a core kind, stored inline.
**Y-statement:** In the context of engine code that names kinds (`profile` in discovery, `profile_regen`, `admin` and the reconciler; `inbox_file` in the drop-folder sweep and two nag checks; `note` and `source` in bundled jobs) while a vault can be installed with `pack="none"` and `ontology.delete_type` removes any kind, facing a fallback path constant, a reconciler exception and an admin config-write branch that exist only because `profile` might be missing — and an intro that tells agents to `entity.create(type="profile")` on vaults where that fails — we decided that **a kind the engine itself depends on is a core kind: packaged in code, registered on every vault whatever its pack, overridable but never deletable**, that **`profile` is the only core kind**, that **a bundled job declares the kinds it needs** and is skipped (and reported) when one is missing rather than failing mid-run, and that **`inbox_file` is renamed `dropped_file`** (folder `Drops/`), accepting one packaged kind definition and a rename that existing vaults take in the supervised migration, because a fallback for a kind that might not exist is a second answer that drifts, and a job-scoped dependency is not an engine dependency.

## Context

- `profile` exists only in the `k` pack. On a kernel-only vault, `profile_kernel_path` falls back to a constant, the reconciler special-cases the kernel file so it is not an orphan, `admin.profile_set` writes it as config with no event, and `intro` advises a create that returns `unknown_type`.
- `inbox_file` is the quarantine card for a file that arrived through the drop folder. It is used only by the `adopt-inbox` job and the two surfaces that nag about unlinked drops. Its name reads like the user's own inbox of notes, which it is not.
- `note` and `source` are used only by bundled jobs (`intro-regen`, `profile-regen`, `extract-shared-sources`).

## Decision

1. **Core kinds are packaged.** Their definitions and templates ship in `a2kay.bootstrap.core`. `OntologyStore.load` registers a core kind the vault does not define. A vault may override one (its `.yml` wins); `delete_type` refuses one with reason `core_kind`.
2. **`profile` is the only core kind.** It is the identity kernel that the engine reads. `statement` stays built in as a derived node, not a file kind.
3. **A job declares its kinds.** `__a2kay_job__["kinds"]` lists them. The scheduler and the trigger dispatcher skip a job whose kinds are not registered; `run_job` refuses it (`job_kinds_missing`); `validate_vault` reports it (`job_kinds_missing`, info).
4. **The drop-folder surfaces follow their kind.** The unlinked-drop nag in `intro` and `validate_vault` runs only when `dropped_file` is registered, and the drop folder inside the vault is read from that kind's pattern, never a constant.
5. **`inbox_file` becomes `dropped_file`**, placed at `Drops/{slug}.md`. The drop folder itself (`A2KAY_INBOX_DIR`) and the `adopt-inbox` job keep their names: that folder genuinely is an inbox.

## Consequences

- `PROFILE_KERNEL_FALLBACK`, the reconciler's kernel exception and `profile_set`'s config-write branch are deleted.
- Existing vaults carry `inbox_file.yml` and `Inbox/files/*.md`; the supervised migration (a2kay-e2l) renames them and re-installs the bundled jobs.

## Rejected

- **Moving `profile` into the kernel pack.** `pack="none"` would still leave a vault without it, and `delete_type` could still remove it.
- **Making `note`, `source` or the drop kind core.** They are job dependencies; declaring them per job keeps the core list from growing with every bundled job.

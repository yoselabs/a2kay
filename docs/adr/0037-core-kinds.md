---
id: 0037
title: Core kinds — what the engine names, it ships
statement: A kind the engine depends on is a core kind: packaged in code, always registered, never deletable; profile is the only one; bundled jobs declare their kinds; inbox_file becomes dropped_file.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0037 — Core kinds — what the engine names, it ships

## Decision

1. **Core kinds are packaged.** Their definitions and templates ship in `a2kay.bootstrap.core`. `OntologyStore.load` registers a core kind the vault does not define. A vault may override one (its `.yml` wins); `delete_type` refuses one with reason `core_kind`.
2. **`profile` is the only core kind.** It is the identity kernel that the engine reads.
3. **A job declares its kinds.** `__a2kay_job__["kinds"]` lists them. The scheduler and the trigger dispatcher skip a job whose kinds are not registered; `run_job` refuses it (`job_kinds_missing`); `validate_vault` reports it (`job_kinds_missing`, info).
4. **The drop-folder surfaces follow their kind.** The unlinked-drop nag in `intro` and `validate_vault` runs only when `dropped_file` is registered, and the drop folder inside the vault is read from that kind's pattern, never a constant.
5. **`inbox_file` becomes `dropped_file`**, placed at `Drops/{slug}.md`. The drop folder itself (`A2KAY_INBOX_DIR`) and the `adopt-inbox` job keep their names: that folder genuinely is an inbox.

6. **No generated owner summary.** The profile is an authored entry point to the owner's person. No bundled job regenerates it or the intro. Discovery uses the authored profile body even when a legacy `me.distilled.md` remains; that file is preserved. Explicit migration removes retired generator job copies without granting job trust. The broader owner/person schema migration is tracked in a2kay-6g7p.23.

## Context

- `profile` exists only in the `k` pack. On a kernel-only vault, `profile_kernel_path` falls back to a constant, the reconciler special-cases the kernel file so it is not an orphan, `admin.profile_set` writes it as config with no event, and `intro` advises a create that returns `unknown_type`.
- `inbox_file` is the quarantine card for a file that arrived through the drop folder. It is used only by the `adopt-inbox` job and the two surfaces that nag about unlinked drops. Its name reads like the user's own inbox of notes, which it is not.
- The earlier bundled intro/profile regeneration and bibliography extraction jobs are retired.

## Consequences

- `PROFILE_KERNEL_FALLBACK`, the reconciler's kernel exception and `profile_set`'s config-write branch are deleted.
- Existing vaults carry `inbox_file.yml` and `Inbox/files/*.md`; the supervised migration (a2kay-e2l) renames them and re-installs the bundled jobs.

## Rejected

- **Moving `profile` into the kernel pack.** `pack="none"` would still leave a vault without it, and `delete_type` could still remove it.
- **Making `note`, `source` or the drop kind core.** They are job dependencies; declaring them per job keeps the core list from growing with every bundled job.

## History

- 2026-11-08: owner retired profile/intro regeneration; authored identity pointers take precedence over generated summaries (a2kay-6g7p.23.1).

- 2026-09-27: decided (owner, architecture grilling session, candidate 2).
- 2026-09-27: §2 amended by [[0038-links-are-declared-in-the-ontology]]. Original clause of Decision 2: "`statement` stays built in as a derived node, not a file kind." Replaced: `statement` became a core kind stored inline (0038), and on 2026-10-01 a kernel-pack inline kind, so the engine names no claim word. [[0043-ontology-v2-one-job-per-kind]] (2026-10-02) later removed `statement`, and also `note` and `dropped_file`.

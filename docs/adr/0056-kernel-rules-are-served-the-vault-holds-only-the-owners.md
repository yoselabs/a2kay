---
id: 0056
title: The kernel's rules are served from a2kay; the vault's constitution holds only the owner's
statement: a2kay serves its plugins' constitution from the installed code, then the vault's own file, which holds only the owner's rules; migrate strips shipped kernel text.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-18
---

# 0056 — The kernel's rules are served from a2kay; the vault's constitution holds only the owner's

## Context

`a2kay init` copied the kernel plugin's `constitution.md` into the vault's `.a2kay/constitution.md` once. The copy
was then the owner's: `migrate` refreshed it only while it was unedited (the seed ledger), and an owner edits it on
the first rule an ingest teaches. From then on no kernel rule reached that vault: the analyst's-notebook brief in
`## global` (2026-10-17) and the observation's five tests in `## nature` (ADR 0055) never arrived in the owner's
vault, whose copy still taught a 2026-07 kernel, hand-renamed. A rule a2kay ships that some vaults never see is not
a rule. `--refresh-ontology constitution` could bring it, only by deleting the owner's rules with it.

## Decision

1. **The plugins' rules are served, never copied.** Each installed plugin's `constitution.md` (today only
   `bootstrap/plugins/kernel/constitution.md`) is read from the installed a2kay on every call
   (`constitution.plugin_rules`), the kernel first. A rule changed there reaches every vault with the next release.
2. **The vault's file is the owner's alone.** `.a2kay/constitution.md` holds only rules the owner added. `init` writes a
   stub for a new vault (`CONSTITUTION_STUB`: one comment saying so, never sent to an agent) and never replaces the
   file, even under `--force`. The file may be absent.
3. **Both reach the agent, in order, apart.** `intro`'s `constitution` carries `engine_rules` (a2kay's own; a vault
   may switch them off, ADR 0042 item 12), `plugin_rules` (the plugins' `global`), `vault_rules` (the owner's
   `global`) and `scopes` (headings from both). `intro(kind=…)` and `ontology describe` give a kind's scoped sections
   from both, the plugins' first (`Constitution.then`). No reader takes kernel text from the vault (ADR 0049).
4. **Migration, format 5.** `a2kay migrate` removes from the vault's `constitution.md` every block (paragraph, list
   item, HTML comment) whose text, whitespace collapsed, equals a block of a kernel constitution a2kay ever shipped,
   or of that version with the kernel kinds renamed (ADR 0053). The versions are data in
   `a2kay_migrations/kernel_constitutions/`, one per commit that changed the shipped file; the list is final, since no
   later version is copied anywhere. The owner's blocks stay in place under their headings, an emptied heading goes,
   and the file opens with the stub's note. The run says what it removed and kept per heading. It lives in the
   migrations package; core never imports it. `VAULT_FORMAT` is 5.
5. **`--refresh-ontology constitution` is gone.** There is nothing shipped to refresh the owner's rules with; naming it
   says so. `prompt.md` keeps the ledger and `--refresh-ontology prompt`: it is a stub with no a2kay rule in it, so it
   does not have this flaw.

## Consequences

- Every vault reads the current kernel rules; a kernel rule changes in one place.
- An owner who disagrees with a kernel rule cannot delete it from their file any more; they add their own rule after
  it, or install no kernel (`--plugin none`).
- A rule the owner copied from the kernel and then reworded is theirs, and is kept: the migration matches exact text
  only, so it never removes a word the owner wrote.

## Rejected

- **A refreshable seed with a merge.** A three-way merge of kernel versions into an owner file conflicts on every
  edit and still lags until the owner runs it.
- **Reading kernel rules from the vault when present, from the code otherwise.** A fallback in core (ADR 0049), and the
  stale copy would keep winning.
- **Removing near matches.** A reworded rule is the owner's judgement; only identical text is a2kay's.

## History

- 2026-10-18: decided (owner, after the observation rules of ADR 0055 never reached the owner's vault).

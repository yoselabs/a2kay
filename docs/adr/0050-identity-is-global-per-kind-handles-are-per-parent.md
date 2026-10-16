---
id: 0050
title: Identity is global per kind; numbers under a parent are declared handles; names resolve lexically
statement: Every kind declares its id and a ref is `type/id`; a number under a parent is a declared handle (`ADR 0007`); names, aliases and handles resolve from the writer's scope outward, identity never.
concerns: [node-model]
status: accepted
decided_by: owner
updated: 2026-10-16
---

# 0050 — Identity is global per kind; numbers under a parent are declared handles; names resolve lexically

## Context

ADR 0036 gave a decision two numbers: `{n}`, its position among its parent's files (`0007-x.md`), and a vault-wide id in
its frontmatter (`id: 256`). People say "ADR 7", the file says `0007`, a link says `decision/256`: three spellings of one
entity, and a position that was not an id yet decided the file name. A labelled link `[[decision/256|ADR 0007]]` was
flagged by the doctor (the label names none of the target's names), and 220 colliding handles had to be demoted to titles
in the owner's vault.

A grilling (2026-10) first proposed making the per-parent number the identity: a qualified ref `project/harbor/decision/7`
in every link and URI. The owner rejected it: a long ref costs tokens in every result, makes graph navigation harder, and
turns a move into a rewrite of every file that links the moved entity.

## Decision

1. **Identity is global per kind, and a kind says what its id is.** Every kind declares `id: {type: number|slug|date|instant|given}`
   explicitly; a kind without it is refused at load. `number` is minted as the highest of the kind plus one (the retired
   high-water mark is per kind); `slug` from the title, a collision taking `-2`, `-3` (the `<parent>-<slug>` fallback is gone);
   `date` and `instant` from the caller or the kind's `time` field; `given` is the caller's. A ref is `type/id` as before.
2. **`{n}` is gone** from the pattern grammar and `duplicate_position` from the doctor. A file's id is written once, as
   ADR 0036 says: in the name when the pattern has an `{id}` slot, else in frontmatter (`id_written_twice` stays).
3. **A number under a parent is a handle, declared.** A kind with `parents:` may declare
   `handle: {format: "ADR {n:04}", scope: parent}` (format required, with `{n}` or `{n:04}`; scope can only be `parent`).
   The server mints the number per parent (the highest under that parent plus one), stores it as the integer frontmatter
   field `handle`, and shows it formatted: `read` and `find` rows carry `handle: "ADR 0007"` beside `type/id`. A caller
   never writes it. Moving the entity to another parent keeps its id and mints a new handle; nothing else changes, because
   links store `type/id`. The kernel declares one on `decision` (`ADR {n:04}`) and one on `list_item` (`{n}`, the row number).
4. **Names, aliases and handles resolve lexically; identity does not.** A `type/id` is exact. Any other text is a name:
   it is looked up in the writer's scope (the entity writing, whose children are the first level), then its parent's, outward
   to the vault root. The first level with exactly one match binds; a level with several is `ambiguous_ref` listing the
   candidates; a name no level holds still binds when only one entity in the vault answers to it. Over the wire with no
   writer the root is looked at first. Writing `[[ADR 0007]]` inside a project binds that project's seventh decision and is
   stored `[[decision/256|ADR 0007]]`.
5. **The doctor checks the names.** `duplicate_alias`: two entities under one parent answer to the same alias or handle.
   `shadowed_name`: a name inside a scope hides one in a scope around it (the same name in two kinds at one scope is not shadowing: a typed ref tells them apart, and a bare name that matches several is the ambiguity rule). Both warn. `link_label_mismatch` accepts the target's
   formatted handle as a label that names it.
6. **Migration.** `a2kay migrate` declares `id` in a vault's kind files, turns a `{n}` pattern into `{id}` plus a `handle`,
   and for each file numbered by position moves the folder number into `handle`, the global frontmatter id into the file
   name (an id that is missing or taken is replaced by the next free one) and renames the file and its attachments folder.
   Links are untouched. It also drops a frontmatter `id` a kind's file name already carries and gives a second file of a
   kind with the same name id (two projects' journals of one day) the suffix `-2`. Files inside an attachments folder are
   never entities. It is idempotent and `--dry-run` reports.

## Consequences

- Refs stay short and stable; a move touches one file. Two numbers per decision end: the id is the identity, the handle is
  the name people use, and the doctor knows the difference.
- A name that is unique in the vault keeps binding from anywhere, so nothing that resolved before stops; a name two
  projects share is no longer silently ambiguous from inside either of them.
- Handles are a name, not an identity: deleting the newest decision of a project frees its number. The id is never reused.

## Rejected

- **Qualified refs (`project/harbor/decision/7`) as identity, with `id.scope: parent`.** Long refs in every result,
  harder graph navigation, and a move that re-ids the entity and rewrites its links.
- **Compound ids (`decision/harbor.7`).** The chain encoded badly into one string.
- **A hidden UUID plus display handles.** The hidden id is the field that drifted (ADR 0032).
- **Keeping `{n}` as a position.** It leaked file layout into the data layer and decided identity by accident.

## History

- 2026-10-16: decided (owner, grilling session). Supersedes the position number of [[0036-file-layout-is-the-file-storage-rendering]]
  (items 4 and the `{n}` half of 5); refines [[0032-folder-path-id-is-identity-numeric-canonical]] (identity stays the global id).
  Replaces the dangling citations of ADRs 0013 and 0016 in code, which point at [[0037-core-kinds]].

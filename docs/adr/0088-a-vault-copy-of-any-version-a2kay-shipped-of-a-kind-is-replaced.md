---
id: 0088
title: A vault copy that is any version a2kay shipped of a kind file is replaced; an edited one is asked about
statement: migrate replaces a vault kind-file copy that equals any shipped version (shipped_kinds.json) and asks about an edited one that lacks a declaration; vault format 13.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-12
---

# 0088 — A vault copy of any version a2kay shipped of a kind file is replaced

## Context

ADR 0056 serves the kernel's *rules* from the code and keeps the vault's file the owner's. The kernel's *kinds* are not
served: `init` copies each kind file into `.a2kay/ontology/`, and the vault's copy is what validates a write. A kind
file a2kay changes after that reaches a vault only through `migrate`. The shipped-kind ledger (`.a2kay/shipped-kinds.yml`)
told "unedited" by the digest of the shipped file the copy last equalled; a copy whose ledger entry was missing or stale
(a vault made before the ledger, a ledger written at another version, a rename step) counted as edited and was only
reported as `kept`, in a line among many. Nothing made a release that added a field refresh the copies, so each such
change needed a hand-written refresh step (PR 58 refreshed `project.yml` and `research.yml`), and the ones that were
not written drifted: on the live vault `conversation.yml` lacked `split_decision` (PR 60/61), so `entity split` and the
`one_call` answer of write-call-minutes were refused `undeclared_field`.

## Decision

1. **`a2kay_migrations/ontology/shipped_kinds.json` lists, per kind file, the digest of every version a2kay ever committed**
   (parsed YAML, so comments and key order do not count; the current one last). `tools/shipped_kind_history/shipped_kind_history.py`
   regenerates it from git history; a test fails until it holds the working tree's version, so a kernel kind change
   cannot ship without its digest.
2. **A vault copy whose digest is in that list is an unedited stale shipped file** and is replaced by the current one,
   ledger or no ledger. No per-kind refresh step is written again.
3. **An edited copy is never overwritten silently.** One that differs and lacks something the shipped file declares is a
   question (ADR 0084, `kind-copy:<kind>`: `refresh` or `keep`), asked once, in the run that brings the vault to format
   13. A differing copy that lacks nothing stays the `kept` report; `--refresh-ontology` still replaces by name.
4. **Vault format 13.** The step is the shipped-kind step that already ran on every `migrate`; the format bump makes a
   vault at format 12 (migrated before this) run it for the owner's question and records that it did.

## Consequences

- A field added to a kernel kind reaches every vault whose copy was never edited, with the next `migrate`.
- An owner's edited kind file is asked about once, not lost and not left drifting unannounced.
- Adding a kernel kind change means running `tools/shipped_kind_history/shipped_kind_history.py` and committing the table.

## Rejected

- **One hand-written refresh step per kind and release.** It is what drifted.
- **Serving kind files from the code like the constitution.** The owner's kinds and edits live in the same directory and
  the ontology loader reads only the vault (ADR 0049); a larger change than this bug.
- **Comparing the copy to the current file only.** It cannot tell a stale shipped copy from an edit.

## History
- 2026-11-12 — accepted from the live-vault bug a2kay-ba8o.70 (split_decision missing on conversation.yml).

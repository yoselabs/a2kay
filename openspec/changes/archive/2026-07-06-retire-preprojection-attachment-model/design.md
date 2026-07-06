# Design

This change is a code removal + a spec-baseline reconciliation. The risk is not
in the code (a dead type; the tests catch any count error) but in the specs:
removing or remapping a baseline requirement can silently write a *false* spec
that no test guards. So the guiding rule is **every REMOVE must have its coverage
confirmed to already live in another baseline capability**, and every MODIFY must
be verified against the shipped code, not assumed.

## Coverage confirmations for the REMOVEs

Verified present in the current baseline before removing:

- `entity-crud` **Upload attachment creates stub plus binary** → superseded by
  `entity-attachments` "create and update attach inline bytes, guarded" +
  "Storing a source attachment on a projecting kind marks the entity pending"
  (which explicitly names itself "the ingest replacement for the removed `upload`
  verb"). The `path` mode is intentionally *not* re-covered — it was dropped;
  `create`/`update` take only inline `file` bytes (confirmed in
  `routers/entity.py`).
- `entity-crud` **Download returns binary** → superseded by `entity-attachments`
  "download is node-scoped, named, and format-shaped" (bytes + 1 MiB ceiling +
  `format="link"` → resource_link) and `resource-retrieval` (resource_link,
  `fetch_resource`, wire ceiling, out-of-bounds refusal). The out-of-vault
  boundary scenario removed here is re-covered by `resource-retrieval`'s
  `fetch_resource` refusal scenario, so no coverage is lost.
- `surface-reconciler` **Upload is dual-mode (inline bytes XOR local path)** →
  the verb is gone and `path` mode with it; inline-bytes ingest is owned by
  `entity-attachments`. Nothing to re-home.

## The audit-log remap (MODIFY, not REMOVE)

The redaction requirement carries live intent — *sensitive binary payloads must
not be logged* — that still applies, just on different verbs. The binary now
rides `create(file=)` / `update(file=)`, so the requirement is remapped to those
verbs rather than deleted. Redaction of `admin.profile_set` is untouched.

## The bootstrap `artifact` bullet correction

The "Timeline, RawSignal, Artifact, ScopingDoc patterns" requirement must be
reproduced in full to drop `raw_signal` (OpenSpec MODIFIED reproduces the whole
requirement). Its `artifact` bullet is independently stale — it still says
`artifacts-md/`, `attachment_role: export`, and a `conversion` block, whereas the
shipped `artifact.yml` is `artifacts/{slug}.md` with `projection: source_role:
source` and no `conversion` block (attachment-projection reshaped it but synced
its delta into a different capability). Reproducing a known-false line would be
irresponsible, so the bullet is corrected to the shipped shape in the same edit.
The associated grouping-folder scenario (formerly `raw-md` + `artifacts-md`) is
rewritten to the single surviving `artifacts/` card-n folder.

## Requirement renames

Two requirement names embed a fact that changes, so they are renamed via
`## RENAMED Requirements` (precedent: `entity-attachments` renamed "the lean ten"
→ "the lean set"), then MODIFIED under the new name:

- "Ten foundational types ship with the package" → "Foundational types ship with
  the package" (count dropped from the name so it never needs renaming again).
- "Timeline, RawSignal, Artifact, ScopingDoc patterns" → "Timeline, Artifact,
  ScopingDoc patterns".

## Non-goal: next_id

`surface-reconciler`'s "next_id allocates the next free id" is also stale
(`next_id` folded into `create` per ADR 0032), but it is a different removed verb
on an unrelated theme (id allocation, not attachments). Bundling it would blur
this change's single concern. Backlogged for a separate reconciliation pass.

---
id: 0095
title: A record not kept in the vault names where it is kept
statement: The inline kind `record` gains one optional generic field, `locator` (a URI such as `b2://bucket/<sha256>` or `file:///...`); with `stored: false` it points at the one copy that exists. Amends ADR 0054 and 0087.
concerns: [ontology, attachments]
status: accepted
decided_by: owner
updated: 2026-12-03
---

# 0095 — A record not kept in the vault names where it is kept

## Context

`record` has `stored: false` for a file the vault does not keep (a recording, a mail). It says that the file is elsewhere, not
where. The agent-session archive (epic a2kay-7mxq) keeps each session's raw transcript in object storage and files a
conversation for the sessions the owner started; that conversation must point at its archive object.

## Decision

1. **`record` gains `locator`**, an optional string: a URI of the file as kept outside the vault (`b2://<bucket>/<sha256>`, `file:///...`).
   The field is generic: nothing in the kind names the writer, the store or the scheme.
2. **`stored: false` plus `locator`** is a record whose one copy lives at the locator. `sha256` (ADR 0087) is the hash of the file
   at the locator, so a reader can check what it fetches.
3. **The vault never fetches a locator.** Reading a record returns the locator as written; resolving it is the reader's business.

## Why

- Without it the conversation says "the transcript exists" and nobody can find it.
- One optional field on the existing kind is smaller than a second kind for archived files.

## Rejected

- **A new kind for archived files**: a second place for the same fact (a file of a conversation) with its own links and reads.
- **Putting the URI in `file`**: `file` is a name inside the conversation's attachment folder (ADR 0054); a URI there breaks that rule.

## Consequences

- ADR 0054 and 0087 stand; their `record` gains a field and no rule changes.
- A scheme the owner's tools cannot open is the owner's to resolve; the vault does not validate schemes.

## History

- 2026-12-03: accepted by the owner (grill for epic a2kay-7mxq).

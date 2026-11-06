---
id: 0076
title: A conversation names its people in full, or says it does not know
statement: A person in a conversation is a resolved person or an honest track label (others, S1); me is the owner; a first name that several persons answer to is refused at write.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-06
---

# 0076 — A conversation names its people in full, or says it does not know

- A conversation's speakers are of three kinds: `me` (always the vault's owner), a named person (a link to a person entity), and a track label (`others`, `S1`, `S2`) that the recorder could not name. A track label is allowed as it is, and is advice to attribute, never a refusal.
- `me` is set by the importer from `Profile/me` (title or legal name) when exactly one person has that title, deterministically; otherwise it stays without a person.
- A field declared `person_names` (a conversation's `participants`) refuses, at write and in the doctor, a value that is one first name when more than one person answers to it (`ambiguous_name`, block). The message names the candidates and the good form: the full name. A name only one person has, or none, is filed. A write is judged on the values it adds.
- Every writer meets the same rule: a person, an AI agent or a job.

## Consequences
Old conversations keep their bare names until the migration (format 9) fills what it can; the rule never blocks a change that leaves a held name alone. Marking unmatched tracks so a query lists them, and the migration, are separate tickets (a2kay-j0oh.3, .4).

## History
- 2026-11-06 — decided by the owner after ask 005 (two Denises in one chat): a bare first name loses an owner, in Action items (ADR 0075) as in `participants` and the recorder's tracks. Blocking from the start, to see how it feels.

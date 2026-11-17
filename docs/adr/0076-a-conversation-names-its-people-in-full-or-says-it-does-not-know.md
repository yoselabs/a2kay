---
id: 0076
title: A conversation names its people in full, or says it does not know
statement: A person in a conversation is a resolved person or an honest track label (others, S1); me is the owner; a first name that several persons answer to is refused at write.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0076 — A conversation names its people in full, or says it does not know

- A conversation's speakers are of three kinds: `me` (always the vault's owner), a named person (a link to a person entity), and a track label (`others`, `S1`, `S2`) that the recorder could not name. A track label is allowed as it is, and is advice to attribute, never a refusal.
- `me` is set by the importer from `Profile/me` (title or legal name) when exactly one person has that title, deterministically; otherwise it stays without a person.
- A field declared `person_names` (a conversation's `participants`) refuses, at write and in the doctor, a value that is one first name when more than one person answers to it (`ambiguous_name`, block). The message names the candidates and the good form: the full name. A name only one person has, or none, is filed. A write is judged on the values it adds.
- A speaker named in full whom no person answers to is created as a thin `person` by the agent that files the conversation, then linked (amended 2026-11-17, a2kay-s9ix.1). The advice says so; nothing refuses a conversation that lacks the person. A first name alone is not a full name: it stays a label, so the two-Quinns case cannot recur. Text that is only mentioned, not spoken, does not create a person on this rule.
- Every writer meets the same rule: a person, an AI agent or a job.
- `find(where={"unmatched_speakers": true})` lists conversations with labels without a person. This boolean is computed in the index from the same rule as the warning, never stored in the conversation. Attribution, file edits and reindexing refresh it. No speakers means false.

## Consequences
Old conversations keep their bare names until the migration (format 9) fills what it can; the rule never blocks a change that leaves a held name alone. Finding unmatched tracks is a2kay-w4jg (recreated from the missing a2kay-j0oh.3); format 9 is a2kay-j0oh.4. It fills only unassigned existing `me` speakers when the profile's title, legal name or an alias names exactly one person by title. Held assignments stay as written; unmatched labels are reported with their file and the person-link form to use. A rerun changes no files. The normal shipped-kind refresh updates an unedited conversation kind; an edited one is reported and kept unless explicitly refreshed.

## History
- 2026-11-17 — the owner asked that a named speaker with no person is created at once, not left a label: the agent saw a name in a call and filed it unlinked, so every later call needed telling. Text only, for the agents that read the advice; jobs have no model and still leave the label (a2kay-s9ix).
- 2026-11-08 — the owner chose a computed index field over an authored marker so the attribution queue cannot drift from the speaker labels.
- 2026-11-06 — decided by the owner after ask 005 (two Quinns in one chat): a bare first name loses an owner, in Action items (ADR 0075) as in `participants` and the recorder's tracks. Blocking from the start, to see how it feels.

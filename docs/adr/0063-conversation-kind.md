---
id: 0063
title: A conversation is one kind; call, meeting, chat and email are its medium
statement: The kind `call` becomes `conversation` with a `medium` (call, meeting, chat, email); a chat or email thread is one, a dictation stays an inbox item; vault format 6.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-10-18
---

# 0063 — A conversation is one kind; call, meeting, chat and email are its medium

## Context

ADR 0054 made a call the occasion: its body our minutes, its files its records, its labels a speaker map. ADR 0055
made every observation name the record it came from. The kernel brief glossed the kind as "a conversation (`call`)".
The owner's vault, measured 2026-10-18 (`reports/grill/conversations.md`), holds 609 calls, every one a recorded
voice or video call from one importer, and none of the owner's chats or email threads: those were filed as `doc`
(one verbatim chat log, 14 bodies made of mail headers, 5 typed chat/thread/log) or `source`, where their words
cannot be cited as a record and the ours/theirs line is wrong. The first filing job's feedback listed "chat thread"
as a missing kind. ADR 0042's gates refuse a `chat` or `email_thread` kind: a chat differs from a call by its medium,
not by what it is, and a medium is a field value. The misfiling has a different cause: a cold agent reads `call`
as a call, so the kind's name, not its definition, kept chats out of it.

## Decision

1. **The rename** (owner, 2026-10-18), everywhere at once, no alias or fallback reader (ADR 0049): `call` ->
   `conversation`, `Calls/` -> `Conversations/`. `link[call]` targets follow (`observation.derived_from`, the
   `assessment` evidence sets); the `record` and `speaker` inline kinds keep their names.
2. **One kind, four media.** `medium: [call, meeting, chat, email]`, default `call`, so no existing file
   changes; `channel: string` names the product (Telegram, Zoom, Gmail). The id stays the start instant: the
   recording start, the first message, the first mail. `recorded_at` becomes `started_at`; `ended_at` is added
   for a thread; `duration_sec` is a recording's length. `record.kind` gains `email` beside `chat`.
3. **A chat export or email thread is a record of the conversation**, role `transcript`, projected like any
   attachment (ADR 0054); the body stays our minutes, `minutes: pending` until written. `speakers` maps a handle or
   address to a person as it maps a diarizer label. A thread exported again is the same conversation with a newer
   record.
4. **A dictation is not a conversation.** One voice with no interlocutor stays an `inbox` item (`source: voice`),
   as ADR 0055's hint already says; a single email or message we received is a `source`; an exchange is a
   conversation. No `voice_note`, `chat`, `thread` or `meeting` kind.
5. **The brief.** The kernel constitution's `global` sentence reads "Documents are ours (`doc`), theirs
   (`source`), a `conversation` or not yet sorted (`inbox`)", and `conversation`'s `when_to_use` names the three
   neighbours: an inbox item, a doc, a source.
6. **Vault format 6** (ADR 0051). `a2kay migrate` (`a2kay_migrations/recordings/conversations.py`) renames the kind file,
   moves the folder and each attachments folder, rewrites `type`, `recorded_at`, every link anchor, `kay://` URI,
   bare ref, the retired-ids ledger, the baseline and the config, and names the docs and sources that look like a
   chat or a mail thread for the owner to convert by hand (it converts none of them).

## Consequences

- An agent filing a Telegram export, a Slack thread or a mail thread has one obvious kind, and the owner's "every
  conversation with Robin" is one `find` across media.
- The owner's recorder importer must write `type: conversation` and `started_at`; an older importer's file is
  refused until it does.
- Excerpt locators (`at`, `message`, `page`) still wait for link properties; a chat or email importer is not built
  here.
- An older a2kay refuses a converted vault and this a2kay refuses an unconverted one, until `a2kay migrate`.
- ADRs before this one keep "call": they are the record of what was decided then.

## Rejected

- Keep `call` and add `medium`: the same model under a name that excludes half its media; the misfiling stays.
- `chat`, `email_thread`, `voice_note` kinds sharing `record` and `speaker`: fails the third gate (differ by medium,
  not by nature), repeats five fields and the minutes guidance per kind, splits every cross-medium query.
- Chats as `source` or `doc`, the vault's shape today: neither ours nor theirs, and the words are a body, not a
  citable record.
- A voice note as `medium: voice_note`: a second home for the 56 inbox dictations and a conversation with one voice.

## History

- 2026-10-18: accepted (owner yes on `reports/grill/conversations.md`, a2kay-6x01.14); amends the `call` kind of
  ADRs 0043, 0053 and 0054; the owner's provenance-design answer "keep `call`" (2026-10-17) is reopened by the
  owner's own "chats should feel like calls".

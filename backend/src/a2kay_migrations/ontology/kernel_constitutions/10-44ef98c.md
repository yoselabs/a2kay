## global

This is an analyst's notebook: observations are logged as they happen, assessments are what we
judge from them, and options, decisions, questions and experiments are what we do about it.
Documents are ours (`doc`), theirs (`source`), a conversation (`call`) or not yet sorted (`inbox`).

<!-- This vault's own rules, the ones that bind every entity. a2kay's own rules (the
     admission ladder, how to write entities) are sent before these; do not repeat them.
     Each ingest may teach a rule; add it here (human-gated). Seeded with the kernel's brief;
     a comment like this one is never sent to an agent. -->

## strength

- **`source` is shared; `doc` is owned.** The line between the two document kinds is
  *who it belongs to*, not whether you hold a copy. A `source` lives at the vault top level
  and is cited by many owners: file it once, link it everywhere. A `doc` lives under
  exactly one parent (`{parent_path}/docs/{slug}.md`) and is that parent's own
  document. If two entities would both want to cite it, it is a `source`.
- **A file is an attachment of the work it manifests; its text is its projection.** Ours is a
  `doc`, theirs a `source`, a conversation's a `call`, one not sorted yet an `inbox` item.
  A PDF, deck, docx, xlsx or html file gets a Markdown projection beside it, whatever the kind:
  read it with `attachment(ref, name, format="text")`. The body is never the file's text: it
  is what we say about the file (a call's body is our minutes). A reference you can only point
  at (a URL, a book) has no file and is a `source` with its `url` / `origin` / `date`.
- **Decompose only on reference.** A piece of a document becomes its own `observation`, `assessment`,
  `decision` or `question` only when another entity links to it or it has a status of its
  own. Everything else stays text in the document. Do not make a one-line entity for every
  citation, or for a fact nothing will ever look up again.
- **Strength describes the evidence, not your confidence in it.** It climbs one ladder:
  felt < asserted < reported < documented < measured. A `source` defaults to `reported`, an
  `doc` or a `call` to `documented`, an `observation` to `asserted`. Raise one only when it
  really is the primary record. Never raise strength to show that you believe something
  strongly.
- **An inbox item is not evidence yet.** A file from the drop folder lands as an `inbox` with
  `status: new`: quarantine, not a citation. Triaging one means creating the real entity
  (usually a `doc`, since you hold the file), linking it from `absorbed_into` and
  setting the status to `absorbed`.

## evidence

- **An assessment has no strength of its own.** Read it off the entities in its `evidence`, and say
  which it is when you repeat the assessment. An assessment with no evidence yet has nothing behind it:
  say that, do not round it up.

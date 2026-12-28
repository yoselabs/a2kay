## global

<!-- This vault's own rules, the ones that bind every entity. a2kay's own rules (the
     admission ladder, how to write entities) are sent before these; do not repeat them.
     Each ingest may teach a rule; add it here (human-gated). Seeded empty. -->

## strength

- **`source` is shared; `artifact` is owned.** The line between the two document kinds is
  *who it belongs to*, not whether you hold a copy. A `source` lives at the vault top level
  and is cited by many owners: file it once, link it everywhere. An `artifact` lives under
  exactly one parent (`{parent_path}/artifacts/{slug}.md`) and is that parent's own
  document. If two entities would both want to cite it, it is a `source`.
- **Reach for `artifact` when you hold a file to project.** `artifact` carries a
  projection: attach the document and its body is extracted into the entity. A reference
  you can only point at (a URL, a book, a paper you read *about*) has no file to project
  and belongs in `Sources/` with its `url` / `origin` / `date`.
- **Decompose only on reference.** A piece of a document becomes its own `signal`, `claim`,
  `decision` or `question` only when another entity links to it or it has a status of its
  own. Everything else stays text in the document. Do not make a one-line entity for every
  citation, or for a fact nothing will ever look up again.
- **Strength describes the evidence, not your confidence in it.** It climbs one ladder:
  felt < asserted < reported < documented < measured. A `source` defaults to `reported`, an
  `artifact` or a `call` to `documented`, a `signal` to `asserted`. Raise one only when it
  really is the primary record. Never raise strength to show that you believe something
  strongly.
- **A capture is not evidence yet.** A file from the drop folder lands as a `capture` with
  `status: new`: quarantine, not a citation. Triaging one means creating the real entity
  (usually an `artifact`, since you hold the file), linking it from `absorbed_into` and
  setting the status to `absorbed`.

## evidence

- **A claim has no strength of its own.** Read it off the entities in its `evidence`, and say
  which it is when you repeat the claim. A claim with no evidence yet has nothing behind it:
  say that, do not round it up.

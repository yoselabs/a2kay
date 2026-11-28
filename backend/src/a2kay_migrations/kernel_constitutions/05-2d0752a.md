## global

<!-- Cross-cutting ingestion rules that bind every entity. Each ingest may teach a
     rule; add it here (human-gated). Seeded empty. -->

## strength

- **`source` is shared; `artifact` is owned.** The settled line between the two evidence
  kinds is *who it belongs to*, not whether you hold a copy. A `source` lives at the vault
  top level and is cited by many owners — file it once, evidence-link it everywhere. An
  `artifact` lives under exactly one parent (`{parent_path}/artifacts/{slug}.md`) and is
  that parent's own document. If two entities would both want to cite it, it is a `source`.
- **Reach for `artifact` when you hold a file to project.** `artifact` carries a
  projection: attach the document and its body is extracted into the entity. A reference
  you can only point at — a URL, a book, a paper you read *about* — has no file to project
  and belongs in `Sources/` with its `url` / `origin` / `date`.
- **Not every citation deserves an entity.** Ask: does this need to be found again as a
  discrete thing? Yes → its own entity. No, but it supports a claim → fold it into one
  synthesis entity alongside its siblings. Neither → do not evidence it at all. A
  bibliography of forty one-line citations that nothing will ever look up again is forty
  entities of noise.
- **Strength describes the evidence, not your confidence in it.** `source` defaults to
  `corroborated`, `artifact` to `documented`. Raise a `source` to `documented` only when it
  really is the primary record. Never raise strength to signal that you believe something
  strongly — that is the same mistake as folding confidence into basis, one scope down.
- **A dropped file is not evidence yet.** Files adopted from the drop folder land as
  `dropped_file` with `status: unlinked` — quarantine, not a citation. Triaging one means
  creating the real entity (usually an `artifact`, since you hold the file) and linking it.
  Nothing should be evidence-linked while it is still a `dropped_file`.

## statements

- **A claim's basis is the strongest `strength` among its `evidence`.** Read it off the
  entities its `evidence` links reach: `documented` beats `corroborated`, and a claim with
  no evidence (or none that exists yet) is `asserted`. a2kay stores no basis — work it
  out when you read the claim, and say which it is when you repeat the claim.
- **Name a link's target as `type/id` or by name.** `link`, `evidence` and `attributed_to`
  are links: write `source/7` or `Acme contract`, not `[[…]]`. A name several entities
  answer to is refused with the candidates — pick one and write its `type/id`. In the body,
  a mention is still `[[…]]`.
- **Confidence never becomes basis.** A source's stated confidence (high / medium / low)
  is say-so, not proof. `basis` derives only from resolved `evidence`
  (asserted < corroborated < documented). Fold a confidence signal into the `content`
  prose as tone (plain / "reportedly" / "possibly") — never into a field, never into
  basis.
- **A temporal qualifier folds into `content` until a field exists.** The statement
  primitive has no `since` / `until`. Write the date as natural prose in the same
  sentence ("...since April 2017"). If structured temporal querying is later wanted,
  that is an ontology change (backlog), not a reason to drop the date.

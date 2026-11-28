## global

<!-- Cross-cutting ingestion rules that bind every entity. Each ingest may teach a
     rule; add it here (human-gated). Seeded empty. -->

## statements

- **Confidence never becomes basis.** A source's stated confidence (high / medium / low)
  is say-so, not proof. `basis` derives only from resolved `evidence`
  (asserted < corroborated < documented). Fold a confidence signal into the `content`
  prose as tone (plain / "reportedly" / "possibly") — never into a field, never into
  basis.
- **A temporal qualifier folds into `content` until a field exists.** The statement
  primitive has no `since` / `until`. Write the date as natural prose in the same
  sentence ("...since April 2017"). If structured temporal querying is later wanted,
  that is an ontology change (backlog), not a reason to drop the date.

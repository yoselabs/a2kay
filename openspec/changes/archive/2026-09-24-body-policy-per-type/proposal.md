## Why

a2kay is a database whose rows are markdown files: frontmatter is the typed row, the body is
a text column. Every type currently gets that column whether it means anything for the type
or not, and nothing anywhere says what a body is *for* on a given type. The stated intent —
"the body should be optional, and we don't even want to encourage creating it" — has no
place to be written down, so it cannot be checked and templates cannot be held to it.

Measured across the live vault (1218 files), every type has a body 100% of the time, and the
median body size splits them into three genuinely different things:

| | median body | what it is |
|---|---|---|
| `scoping_doc` 9518 · `artifact` 8366 · `journal` 5461 · `register_item` 2324 · `decision` 1740 | large | the body **is** the content |
| `person` 73 · `company` 90 · `purchase_list` 147 · `source` 40 | tiny | a one-line fact that wants a field |
| `timeline` 38 | tiny | **231 of 235 are byte-identical template boilerplate** |

The third row is the sharpest: `# Timeline\n\n## \n\n- Created.` repeated 231 times carries
no information at all. Nothing encouraged those bodies except the template, and nothing could
have flagged them, because the type never declared that it did not want one.

**Two of this change's own founding assumptions did not survive that measurement**, and are
corrected here rather than implemented: the bead proposed `forbidden` for `person` and
`register_item`. `register_item` bodies average 2324 characters of real content. `person`
bodies are 41 distinct one-line facts ("IT Manager, Acme Consulting. Leads SAB") — real content that
belongs in a field, which is `graph.mention_clusters`' territory, not a thing to forbid.
**No current kernel type warrants "a body here is a mistake."**

## What Changes

- `EntityType` gains `body`, a policy beside `projection` rather than an entry in `fields`.
  A `FieldSpec` is a frontmatter YAML key, and a `body` key would be a second spelling of the
  file's own text — the one-notion-of-absence rule in AGENTS.md §2.
- Four modes: `optional` (default — a body may exist, nothing is asserted), `expected` (the
  body carries the content; an empty one is a warning), `none` (the type is fully described
  by its frontmatter; a body is an authoring mistake), and `derived`.
- **`derived` is not settable.** A type with a `projection` has a machine-written body by
  definition, so the mode is *read off* `projection` rather than declared twice. Declaring
  `body` alongside `projection` is a schema error, which resolves the question of what
  happens when the two disagree: they cannot.
- A new `body_policy` check, warn by default, overridable per type through the existing
  `validation_overrides` like any other check.
- The k pack declares `body` for every kernel type, from the measurement above. Nothing is
  `none` today, and that is recorded rather than hidden — the mode exists so a type can say
  it, and so an imported schema can.

**Not in scope.** Repairing the 231 boilerplate `timeline` bodies, and stopping the template
that emits them. That is a pack change with its own migration question and is filed separately
— this change is what makes it *statable*, by giving `timeline` a declared `expected` body it
demonstrably does not have.

`required` is deliberately not a fifth mode. A stub is a legitimate intermediate state, and
`expected` (warn) already says what is meant; blocking on an empty body would refuse the first
save of a document someone is about to write.

## Impact

- `EntityType` gains one optional field; every existing ontology `.yml` stays valid, since the
  default is `optional` and asserts nothing.
- New warn-severity check. No gate change — `GATE_BLOCK` stays empty.
- Specs touched: `ontology-engine`, `validation-service`. Bead: `a2kay-a93`.

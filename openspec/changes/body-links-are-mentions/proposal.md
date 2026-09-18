## Why

a2kay stores two kinds of link and calls them the same thing.

A **frontmatter relation** is a declared, typed claim: the schema names the relation, the
value names the target, and the edge carries that relation's name (`about`, `supported_by`,
`attributed_to`). A **body `[[wikilink]]`** is prose — someone wrote a name in a sentence.
Both currently produce edges, and the body ones are stored as `edge_type='wikilink'`.

Two problems follow.

**The name means two things.** `wikilink` is already an `origin`/`authored` value meaning
"this reference was *spelled* as a link" — which is true of frontmatter refs authored as
`[[…]]` too. Using it as an `edge_type` as well makes `edge_type='wikilink'` and
`origin='wikilink'` unrelated facts wearing one word. The graph-index spec never sanctioned
this: it lists `edge_type` examples as `contains`, `references`, `of`, `attachment_of` —
relation names, not spellings.

**A mention blocks a commit.** `GATE_BLOCK = {"broken_ref"}` makes an unresolved body link a
gate failure, so a sentence naming something that does not exist yet stops a sync. This is a
foreign-key constraint on a free-text column. It is also what makes an imported vault
unusable: a migrated Obsidian vault contains thousands of body links to notes that were
never migrated, and today every one of them is a blocker.

Measured on the live vault (2441 nodes): 258 typed frontmatter edges against 1060 body
links, of which 864 distinct pairs have no frontmatter equivalent and 289 nodes are
reachable *only* through a body link. Body links are not noise and must keep producing
edges — they are simply a weaker claim than a declared relation, and the storage should say
so.

## What Changes

- **Rename the body-link `edge_type` from `wikilink` to `mention`**, and migrate existing
  rows. `origin` and `authored` keep the value `wikilink`, where it is accurate — the
  spelling of the reference, not the kind of claim.
- **Body mentions never block the gate.** `GATE_BLOCK` becomes empty and the gate's
  body-link scan is removed. `broken_ref` stays a warn-severity finding in
  `validate_vault`, and `graph.broken_refs()` is unchanged — the report keeps its position
  and suggested targets.

**Deliberately out of scope.** Whether an unresolved *frontmatter relation* should block the
gate is the symmetric question, and the answer is not "obviously yes": a forward reference
is a supported authoring flow (the edge stays pending until `resolve_pending` binds it), and
frontmatter refs do **not** block today. Changing that is a separate decision with its own
migration cost, filed rather than folded in.

Not a rename of `graph.broken_refs()`, `origin='wikilink'`, `authored='wikilink'`, or
a2kay's `wikilink_anchor` helper — all three remain correct.

## Impact

- **Stored data:** every `edge` row with `edge_type='wikilink'` is rewritten to `'mention'`
  by a schema migration. The graph is derived and rebuildable, so a reindex is the fallback.
- **Callers:** anything filtering `edge_type='wikilink'` (backlinks by kind, `graph.walk`'s
  `edge_filter`) must ask for `'mention'`. The default, unfiltered paths are unaffected.
- **Gate:** a vault with dangling body links now passes. The ratchet baseline keeps working
  unchanged; it simply has one fewer check to grandfather.
- Specs touched: `graph-index`, `validation-service`. Beads: `a2kay-oa8`, `a2kay-ksk`.

## Context

Step 2 of 4. The whole sequence and every settled sub-decision is in
[`docs/design/entity-store-2026-09.md`](../../../docs/design/entity-store-2026-09.md).
This file records what is decided here.

## Decisions

### `EntityURI` is the ref — no new type

The design conversation called the address an `EntityRef`. `core/uri.py` already has
`EntityURI`, a frozen `(type, id)` dataclass, and it is already what every uri string is
built from. Introducing a second name for the same pair would be the fourth spelling of
one concept in a codebase that just finished collapsing four spellings of "entity".

What `EntityURI` gains is `core.uri.ref(type_, id_)`, which applies `canonical_id` on
construction. Today four sites each remember to canonicalize and one of them once did
not — `create` returned a uri naming a node the graph did not contain, so the graph half
of its own id-collision guard could never fire.

### What the store holds, and what stays at the verb

The store holds the vault root, the ontology, the validation service, the graph and the
index set — which is what `EntityRouter` holds today minus two things.

Those two stay at the verb, because neither is about storage:

- **read enrichers** run after a document is in hand and populate an additive `meta`
  envelope for the wire. That is a projection for a different reader.
- **the change bus** is post-commit notification. The store reports *whether* something
  changed; deciding that a change is worth announcing, and to whom, is the verb's.

Composition rules (`_check_composition_or_raise`, `_required_referrers`) also stay at the
verb. They are graph policy about what an entity is allowed to be, not about where its
bytes go, and moving them in would make the store the place all entity logic accretes.

### The store validates, because a create cannot be split around it

An earlier draft of this design had the store compose a document and the verb validate it
before handing it back to be written. Writing it out showed why that does not work:
`create` resolves a path, mints an id, loads a template, renders it, validates, writes the
file, stores an attachment, emits companions and refreshes the indexes — and every one of
those steps needs the previous one's output. Splitting validation out of the middle means
the verb holds the resolved path and the pattern arguments between two calls, which puts
placement back above the store for the sake of a seam nothing varies across.

So the store holds `ValidationService` and refuses a blocking entity itself. Validation is
part of writing an entity correctly.

What stays at the verb is graph policy — `_check_composition_or_raise` and
`_required_referrers`. Those answer what an entity is *allowed to be* (may this type sit
under that parent; would deleting this orphan a structural child), not where its bytes go.

### `Entity` keeps ruamel's comments, via a pass-through validator

A plain `dict[str, Any]` field does not: pydantic's own `dict` validation rebuilds the
mapping, which drops the comment attachments ruamel hangs off a `CommentedMap`. Measured,
not assumed — an `Entity` round trip stripped every comment from a file.

The first fix was to forbid the round trip: no `Entity.to_document()`, comments confined
to the store's `Document`. That is the wrong fix, because it leaves the landmine in place.
`frontmatter_io.write(path, Document(frontmatter=e.frontmatter, body=e.body))` is the
obvious line to write, it type-checks, and it silently deletes the file's comments.

`Frontmatter = Annotated[dict[str, Any], PlainValidator(lambda v: v)]` hands the map
through untouched, so `to_document()` is safe and the obvious line is the correct one.
Comments stop at the wire instead, where they should: `EntityRead.frontmatter` is a plain
`dict[str, Any]`, so pydantic rebuilds the map on the way out to MCP.

There is still no `Entity.merged()`. `yaml_merge.merge_into` merges into the base map IN
PLACE, so a merge method on a frozen model would either mutate its own receiver or
deep-copy a map it has no reason to copy. Merging a patch is the store's job.

### Idempotence is decided on the canonical form, not the bytes

`save` compares `version.compute_version(merged)` against the current version rather than
comparing file bytes. That is already the repo's notion of "the same document" — keys
sorted, line endings normalized, one trailing newline — so a rewrite that only reorders
frontmatter keys correctly counts as no change. Comparing bytes would report a change for
a reordering that `entity.read` cannot even see.

## Risks

- **The store becomes a god object.** Mitigated by the split above: 
  composition rules, enrichers and events stay out. If a fourth concern wants in, that is
  the signal to split `VaultPlacement` out (already filed as `a2kay-641.6`).
- **The memory adapter drifts from the disk one.** Mitigated by running one shared
  conformance suite against both adapters, rather than writing tests per adapter.
- **`changed: bool` is a wire addition on a pinned surface.** `tests/test_mcp_surface_invariant.py`
  must be updated deliberately in the same commit, never as a side effect.

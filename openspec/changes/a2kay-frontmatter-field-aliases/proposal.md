# Frontmatter field aliases

## Why

A live eval against the real vault (`~/Documents/Kay`, a raw slice of the actual KB) surfaced a hard migration wall: **every imported entity indexes with `title = null`**. The cause is a vocabulary mismatch, not a bug — the real KB labels entities with `name:` in frontmatter, while a2kay's kinds declare their human-label field as `title:` (or `display_name:` for `person`/`profile`). So on import each file fails two ways at once:

1. The **required-field check** fires `missing:title` (the label is under `name:`, not `title:`).
2. The **graph index** and **list summaries** read the label literally as `title`, so the node's title column comes back null.

The KB is years of real content; rewriting every file's frontmatter to satisfy the reader is the wrong direction. The reader should accept the vocabulary the corpus already uses. This is the migration-gating primitive: without it, importing an existing KB produces a graph of untitled, validation-flagged nodes. It is also the reusable foundation the parked **R147 OKF `kind`↔`type` adapter** will build on — same shape (declare on the ontology, resolve on read).

## What Changes

- **Kinds can declare read-side aliases for a field.** `FieldSpec` gains `aliases: tuple[str, ...]` (default empty), round-tripped through the ontology YAML exactly like the existing `enum`. Aliases are a **read/parse-side** concern only — the write path is unchanged (`create` still writes the canonical `title:`).
- **One resolver, two primitives, single source of truth.** `core/schema.py` gains `field_value(frontmatter, fieldspec)` (value at the canonical key, else the first present alias, else `None`), `field_present(frontmatter, fieldspec)` (canonical key **or** any alias key exists — preserving today's key-existence semantics, including explicit nulls), and `label_field(schema)` (the kind's human-label `FieldSpec`: the `title` field if declared, else `display_name`, else none).
- **The three read-side label sites route through the resolver.** The graph indexer's title extraction (`graph_indexer.py`), the `list_` summary title (`entity.py`), and validation's required-field presence (`validation.py`) all resolve through the primitives above, so an alias-present field **both** indexes/summarizes a title **and** satisfies the required-field check.
- **Bootstrap kinds declare `aliases: [name]` on their label field.** The eight `title`-bearing kinds (`note`, `artifact`, `raw_signal`, `timeline`, `scoping_doc`, `adr`, `research`, `project`) alias `title` ← `name`; the two `display_name`-bearing kinds (`person`, `profile`) alias `display_name` ← `name`. (This corrects the original scoping note, which assumed all ten carry a `title` field — two carry `display_name`.)

## Capabilities

### New Capabilities
<!-- none: this refines existing capabilities -->

### Modified Capabilities
- `ontology-engine`: `FieldSpec` carries an optional read-side `aliases` list that round-trips through YAML; a shared resolver (`field_value` / `field_present` / `label_field`) is the single source for canonical-or-alias field resolution.
- `graph-index`: node title is resolved through the kind's label field and its aliases, not read literally as `title`.
- `validation-service`: required-field presence is satisfied by the canonical field **or** any of its declared aliases.
- `entity-crud`: `list_` summary title resolves through the kind's label field and its aliases.
- `bootstrap-ontology`: the shipped kinds alias the legacy `name` key onto their label field so an existing KB imports with titles intact and no spurious required-field findings.

## Impact

- Affected specs: `ontology-engine` (aliases + resolver), `graph-index` (title resolution), `validation-service` (required-field presence), `entity-crud` (`list_` summary title), `bootstrap-ontology` (`name` alias on shipped kinds).
- Affected code: `core/schema.py` (`FieldSpec.aliases` + `field_value`/`field_present`/`label_field`), `services/ontology_store.py` (`_field_to_yaml`/`_field_from_yaml` round-trip, list→tuple coercion), `services/graph_indexer.py` (title extraction), `routers/entity.py` (`list_` summary title), `services/validation.py` (`_check_required_fields`), `bootstrap/ontology/*.yml` (ten kinds gain a `name` alias on their label field).
- Non-goals: no write-path change (canonical `title:` is still written); no type-checking of the aliased value on import (the canonical write path already type-checks; read-side import is lenient by design); no alias for keys other than the label field in v0.1; the R147 OKF `kind`↔`type` adapter is a separate future change that reuses this primitive.

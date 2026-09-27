## Context

ADR 0036 records the model. This file records how the code reaches it.

The domain `Entity` (`core/entity.py`) is `type · id · uri · path · version · frontmatter ·
body`. The file storage is the only module that knows how that entity maps to a path and a
frontmatter block. Today that knowledge is spread across `core/file_pattern.identify_type`,
`graph_indexer._id_for` / `_entity_uri` / `_iter_md_files`, `sync._node_from_pattern`,
`reconciler._identify` and the `entity_*` modules.

## Goals / Non-Goals

**Goals**
- One parse and one render, both inside `a2kay.services.files`.
- An address that cannot be non-canonical.
- The id written once; `{n}` a per-folder position.
- An import contract that keeps it that way.

**Non-Goals**
- Moving `core/vault_placement.py`, `core/file_pattern.py` or `core/frontmatter_io.py` out
  of `core`. `core.schema` derives `placement` from them and `core.entity` holds
  `Document`; splitting `core` is architecture candidate 6.
- Migrating the real vault (a separate bead, supervised).
- Any wire change.

## Decisions

### D1 — `EntityURI` validates and canonicalizes itself

`__post_init__` checks `type` against `[a-z][a-z0-9_]*` and `id` against
`[A-Za-z0-9._-]+`, raising `URIError`, then stores `canonical_id(id)`. `uri.ref(type_, id_)`
stays because it accepts a non-string id (`id: 85` parses as an int). `uri.build` is
deleted: it was `parse(f"...")`, which is now what construction does.

Statement ids are 16 hex chars; an all-digit digest (about 1 in 2,000) loses its leading
zeros. Every constructor takes the same path, so the id is still stable.

`Entity.ref`, `retrieval.ref_to_uri`, `entity_reader` and `graph_indexer._entity_uri`
stop calling `canonical_id` themselves.

### D2 — The package

```
services/files/
  __init__.py      re-exports the public names below
  identity.py      FileIdentity; identify(rel, frontmatter, schemas); id precedence (ADR 0032)
  walk.py          iter_indexable(vault, paths); read_entity(vault, rel, schemas); iter_entities(...)
  placement.py     was services/entity_placement.py (render side: args, {n}, relocation)
  compose.py       was services/entity_compose.py
  attachments.py   was services/entity_attachments.py
  store.py         VaultEntityStore, split out of services/entity_store.py
```

The `EntityStore` Protocol and its outcome models stay at `services/entity_store.py`, and
`MemoryEntityStore` stays at `services/entity_store_memory.py`: one is the interface both
storages satisfy, the other is the second storage. Neither is file storage.

`services/entity_reader.py` folds into `placement.py`. The old module paths are deleted,
not re-exported: a2kay has no external importers, and a shim is a second name for one
thing.

`FileIdentity` is a frozen model: `type`, `id`, `uri: EntityURI`, `captures`. It is what
the identity question returns for a caller that has a path but has not read the file
(sync) or reads it anyway (indexer). `read_entity` returns the domain `Entity`. `type_of`
is the type half alone, for a caller that must not fail on an id it never asked about
(the reconciler's orphan test, the declared-type checks).

### D3 — One identification rule, two inputs

`identify(rel, frontmatter, schemas)` is today's `identify_type` plus `_id_for`: a declared
`type:` wins when its pattern also matches; otherwise the most specific pattern wins, ties
by type name. The id comes from the `{id}` capture, then frontmatter `id`, then the `{slug}`
capture, then the file stem, canonicalized.

Passing an empty mapping gives the path-only answer that `type_mismatches` and
`move`'s declared-type rewrite need. Sync reads frontmatter for a dirty file the graph has
not indexed (`read_entity`), so sync and the indexer always agree.

### D4 — Walkers ask, they do not parse

`index_vault`, `reconciler.scan` and `migration.provenance` take entities from
`iter_entities` / `read_document`. `search.index` reads documents through `read_document`
and names them with `identify`, because it also indexes markdown that is no entity. The
validation gate still reads the file it was handed (it checks that file's own content)
and names its type with `type_of`. Reading is
total: an unparseable file is logged at debug and skipped, exactly as the indexer does
today. `reconciler` stops using `rglob` and uses the same walk.

### D5 — The id is written once

`compose` writes `id:` into frontmatter only when the kind's pattern has no `{id}` slot.
When the template carries an `id:` line (the kernel `project.md`, `person.md`,
`research.md` and K `company.md` do), compose removes the key for `{id}`-slot kinds, so
templates need no edit, and the id stays in the render context so a body can still say
`# P{{ id }}`. The K pack drops `id` from `fields` for company, person, project, research
and source. The first four become `{id:03}`; `source` keeps `{id}` because
`extract_shared_sources` names sources by content hash.

A width is a minimum both ways. `resolve` pads and never truncates, so the reverse regex is
`\d{N,}`: id 1000 reads back, and a two-digit `12-notes.md` still does not fall into the
loose `register_item` pattern (429 such files in the real vault). A value the pattern
cannot take — a word under `{id:03}` — is `ValidationError(placement_arg_invalid)` on
create and `NotFoundError` on read.

Reads are unchanged: `_id_for`'s precedence already puts the path first, so a file that
still carries `id:` is read the same way. `id_mismatch` keeps reporting the disagreements
until the vault migration strips them.

### D6 — `{n}` is a position in the parent's folder

`build_args` stops setting `n = id`. When a pattern needs `{n}` and the caller supplies
none, placement lists the target folder, reverse-matches every file against the pattern,
and takes the highest `n` plus one (1 in an empty folder). A caller may pass `n`
explicitly (the migration writer keeps hand-numbered files). The id of a `{n}` kind is still
minted vault-wide (`mints_numeric_id` is unchanged) and written to frontmatter.

`move` re-mints `{n}` when the destination folder differs from the source folder; a move
within one folder keeps its number. The old code carried `n` over (and set it to the id),
which would collide.

`MemoryEntityStore` still fills `{n}` with the id for the path it reports. It has no
folders to count, and its paths exist only so tests can assert placement; the vault
adapter is the one the position rule governs.

The fallback in `entity_reader` that guesses a path from an id (`{"id": x, "n": x,
"slug": x}`) is refused for `{n}` patterns: a position cannot be guessed from an id.
`ontology_store.declared_path` has the same guess, used only for the identity kernel
(`Profile/me.md`) and the inbox directory; neither pattern has `{n}`, and it moves into
the file storage.

### D7 — The meta-schema and validation

`meta_schema` refuses a `file_pattern` whose placeholders include `n` but not
`parent_path` (reason `ordinal_without_parent`). `validate_vault` reports two files in one
folder whose `{n}` captures are equal as `duplicate_position` (warn, never block: it is a
naming problem, not a broken entity).

### D8 — The contract

A new import-linter `forbidden` contract: outside `core`, only `a2kay.services.files.placement`
imports `a2kay.core.file_pattern`. Inside `core`, `vault_placement` wraps it and
`meta_schema` uses it for `ordinal_without_parent`; `core.schema` no longer imports it at
all, which ends the `file_pattern` ↔ `schema` cycle.

Still reading placement facts outside the file storage, deliberately left: the graph
indexer's containment binding (`is_container`, `needs_parent`, the `parent_path` capture)
and `id_mismatches`, which derive graph facts from folder nesting, and discovery's
`directory_hint`, which tells an agent where a kind lives. Moving them buys an extra
indirection and no second reader. The
markdown-owner contract loses its `graph_indexer`, `search.index`, `reconciler` and
`migration.provenance` lines and gains `files.walk`; the owner lines name the modules of
`a2kay.services.files`.

## Risks / Trade-offs

- **The move is large.** Mitigated by doing it in order: D1 (independent), then the
  package move with no behaviour change, then D3/D4 one walker per step, then D5–D7. Each
  step ends with `make check` green.
- **Listing a folder to mint `{n}`** is O(siblings) per create. Decision folders hold tens
  of files.
- **A second copy of the id disappears for new files only.** Until the migration, the
  vault has both shapes. Reads already handle both.

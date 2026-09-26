# ADR 0036 — How an entity looks on disk is the file storage's rendering; the id is written once

**Date:** 2026-09-26
**Status:** Accepted (Alex, in an architecture review grilling session). Revises [[0032-folder-path-id-is-identity-numeric-canonical]]: the frontmatter id is no longer a secondary copy for kinds whose name carries an `{id}` slot.
**Y-statement:** In the context of an entity that is written as a markdown file whose folder name and frontmatter both carry its id — which disagree in 11 of 283 numbered folders in the real vault — and a `{n}` file-name number that the code fills with the vault-wide id while the vault itself numbers decisions per project, we decided that **everything about how an entity is laid out as files is the file storage's rendering and not domain data**: the id is written **once** (in the name when the kind's `file_pattern` has an `{id}` slot, otherwise in frontmatter), `{n}` is a **position inside the parent's folder** and never an identity, zero-padding stays in names and is written by the pattern (`{id:03}`), and only the file storage reads `file_pattern` — accepting a supervised one-time strip of `id:` from existing numbered files and new vault-wide ids for the per-project-numbered decisions, because two copies of one value drift (the real vault proves it), a per-project number cannot be an identity (14 projects each have a decision `0001`), and a data layer that knows file names cannot be given a second storage.

## Context

Grilling architecture candidate 1 ("one module turns path/id/uri into each other") surfaced three facts:

- `_id_for` reads the id from the path first, then frontmatter, then slug, then stem. Types with an `{id}` slot carry the id twice. In the real vault 11 of 283 disagree: 7 are a different number (`075` vs `id: 61`, an older numbering with a gap of 14), 4 carry a letter prefix (`P166`).
- `{n:04}` in `decision` and `register_item` names is filled with the vault-wide id (`entity_placement.build_args`: `args.setdefault("n", id_)`), so a new decision in a project with two decisions is `0042-x.md`. The real vault numbers per project: 22 `decisions/` folders, 14 start at `0001`.
- The path pattern is read by the indexer, search, sync, the reconciler, validation, the entity reader and the memory store, each asking its own version of "which entity is this file".

## Decision

1. **The rendering belongs to the file storage.** The domain entity is `type · id · parent · fields · body`. Names, folders, padding, `{n}`, and where the id is written are decided by the file storage (`a2kay.services.files`) and nowhere else. A second storage would never see them.
2. **`file_pattern` and `shape` stay in the kind `.yml`.** Every kind carries its storage configuration; today that is file storage's. Only the file storage reads it. No migration of packs.
3. **The id is written once.** `{id}` slot in the name → the name holds it and frontmatter does not. No `{id}` slot → frontmatter holds it. A slug-named entity keeps its identity across a slug rename because the frontmatter id does not move.
4. **`{n}` is a position among the parent's children.** The next number is the highest `{n}` already in the target folder plus one; gaps are never reused; a move takes the next number in the new folder (links use the id and survive); a `{n}` in a pattern with no `{parent_path}` is refused by the meta-schema; two files with the same `{n}` in one folder are a validation finding.
5. **Numeric ids stay canonical and names stay padded.** `085` and `85` remain one identity (ADR 0032). Names are padded by the pattern width (`{id:03}`), because Finder and Obsidian sort names as text. A width is a minimum both ways: `resolve` pads to it and never truncates, so id 1000 is written `1000-x` and must read back; fewer digits do not match, which keeps a loose pattern like `{parent_path}/{n:04}-{slug}.md` from claiming the 429 `02-topic.md`-style files in the real vault. The K pack pads company, person, project and research — kinds numbered by a counter. `source` keeps `{id}`: `extract_shared_sources` names a source by a content hash (`edb61e11`), which is how a re-run finds what it already made.
6. **`type:` stays in frontmatter** even though the folder implies it: OKF readers outside a2kay only know a file's kind through `type:`. The path wins on disagreement, as before.

## Consequences

- One parse (file → entity) and one render (entity → file), both in the file storage. Walkers keep walking but ask the file storage what each file is. An import contract keeps the pattern engine inside it.
- A word id for a padded kind (`project/c1`) is an input error on create (`placement_arg_invalid`) and "not found" on read, never a crash from the pattern engine.
- `EntityURI` canonicalizes and validates when constructed, so a non-canonical address cannot exist.
- Existing numbered files carry `id:`; a supervised migration strips it (folder wins), after Alex reviews the 7 different-number files. Until then `id_mismatch` keeps reporting them.
- Existing per-project decision numbers (`id: 0001` in 14 projects) collide as ids; the same migration gives them vault-wide ids and keeps their file names.

## Rejected

- **A `numbering: per_parent` key on the relation or kind.** Numbering is a rendering detail; putting it in ontology metadata leaks file layout into the data layer.
- **Dropping zero-padding from names.** Text sort breaks (`100-x 12-x 85-x 9-x`).
- **Moving layout to its own pack file.** Buys nothing until a second storage exists, and migrates every pack.
- **Keeping both copies of the id.** The real vault already has 11 disagreements.

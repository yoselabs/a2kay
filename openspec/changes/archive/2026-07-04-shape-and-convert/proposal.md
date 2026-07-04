# Shape and convert

## Why

Today a kind's **file shape** — *leaf* (a flat `{id}-{slug}.md`) vs *container* (a `{id}-{slug}/README.md` folder that can hold children) — is only implicit in its `file_pattern` string. Nothing declares it, nothing validates it, and `entity.convert` will happily relocate a node across shapes without checking whether the move is safe. Converting a container that still has children down to a leaf would orphan those children (their parent folder vanishes), and there is no guard against it.

Design decision **D7** (node-model architecture) makes shape a deliberate, per-kind property: shape is declared in the schema, `convert` changes a node's kind (and therefore its shape) while **preserving identity**, and a **downgrade** (container→leaf) is allowed only when the container is **childless**, checked against the live graph. This keeps shape deterministic (declared, never runtime-inferred from a single node gaining a child) and keeps `convert` a local, id-preserving operation rather than a corpus-wide link break.

This change makes shape explicit and makes `convert` safe. It builds on the folder-primary identity keystone (ADR 0032): because identity comes from the path `{id}` capture, a shape-crossing convert that keeps the same `{id}` keeps the same node identity and touches zero inbound links.

## What Changes

- **`shape` becomes a declared property of `KindSchema`** (`leaf` | `container`), loaded and dumped through the ontology store, surfaced in `intro`.
- **Schema-load consistency check**: a kind's declared `shape` must agree with its `file_pattern` (container ⇒ the pattern materializes a per-node folder, e.g. ends in a directory segment + `README`; leaf ⇒ a flat file, no per-node folder). A disagreement is a validation finding, not a silent mismatch.
- **`convert` becomes shape-aware and childless-guarded**: converting to a kind of a different shape relocates the file per the new `file_pattern` (already the behavior) but now **blocks a container→leaf downgrade when the source container still has children**, checked via a synchronous reindex + graph query. Identity (`id`) is preserved across the crossing; no link rewrites (id-anchored links, ADR 0032).
- **Bootstrap ontology kinds gain explicit `shape`** matching their existing `file_pattern` (container kinds: project/research/etc. with `README.md`; leaf kinds: adr/timeline/etc.), so the new consistency check passes on the shipped ontology.

## Impact

- Affected specs: `ontology-engine` (shape property + consistency check), `entity-crud` (shape-aware, childless-guarded convert), `bootstrap-ontology` (shape on shipped kinds).
- Affected code: `core/schema.py` (shape field, parse/dump, consistency helper), `services/ontology_store.py` (round-trip shape), `routers/entity.py` (childless guard in convert), `services/validation.py` (shape↔pattern finding), `routers/meta.py` / `intro` (surface shape), `bootstrap/ontology/*.yml` + mirrored `.a2kay/ontology/*.yml`.
- No MCP surface change: `convert` stays CLI-surfaced (bulk migration is an operator act, D7 / Change 6). Reads and writes of existing nodes are unaffected. Depends on Change 1 (composition/cardinality already landed).

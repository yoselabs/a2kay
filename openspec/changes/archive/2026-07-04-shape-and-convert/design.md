# Design — shape-and-convert

## Context

Design record D7 (docs/design/node-model-architecture.md) makes file **shape** a per-kind property and `convert` the sole way to change it, id-preserving, downgrade-iff-childless. Change 1 already landed composition/cardinality (the graph knows a node's children). Change 5 / ADR 0032 made identity folder-primary: identity is the path `{id}` capture, so a shape-crossing convert that keeps the same `{id}` keeps the same node and touches zero inbound links. This change adds the missing declaration, the missing safety check, and the consistency guard between them.

## Goals

- Shape is **declared** on the kind, not inferred at runtime per node (determinism, D7).
- `convert` never orphans children: container→leaf is blocked while the source has children.
- Backward compatible: ontology YAML that predates `shape` still loads (shape inferred from `file_pattern`), and the shipped ontology declares shape explicitly so nothing infers in practice.
- No new MCP surface, no link rewrites, id preserved across the crossing.

## Decisions

### D-1 — `shape` is an optional declared field with a deterministic inference fallback

`KindSchema` gains `shape: Shape | None = None` where `Shape = Literal["leaf", "container"]`.

- **Declared** (bootstrap ontology and any authored kind): the value is authoritative.
- **Absent** (legacy YAML): `effective_shape()` infers from `file_pattern` — a node is a **container** iff it *owns its own folder*, i.e. one of its own identity placeholders (`{id}` or `{slug}`) appears in a **directory** segment of the pattern; otherwise it is a **leaf**. `{parent_path}` never makes a container (it is the *parent's* path, not this node's identity), and an `{n}` counter is an ordinal, not an identity. This classifies the shipped patterns: `Projects/{id}-{slug}/README.md` and `People/{id}-{slug}/README.md` → container; `…/decisions/{n:04}-{slug}.md`, `Notes/{slug}.md`, and the parent-nested singletons `{parent_path}/timeline.md` and `Profile/me.md` → leaf (flat files that own no folder and hold no children).

Rejected: making `shape` mandatory immediately (breaks existing vault ontologies on load). Rejected: inferring only, never declaring (D7 wants determinism; inference is a compat fallback, not the model).

### D-2 — Schema-load consistency check: declared shape must match the pattern's implied shape

When `shape` is declared, it must equal the inferred shape of its `file_pattern`. A mismatch (e.g. `shape: leaf` on a `…/README.md` pattern) is a `schema_shape_mismatch` finding surfaced by `validate_vault` (warn-level: it is an authoring error, not a data-safety threat, and the effective behavior follows the pattern). This lives beside the existing Change 1 `file_pattern`↔cardinality consistency check in the validation service.

Rejected: raising on register. A parent kind can be legitimately mid-edit; the vault validator is the right surface, consistent with how Change 1 reports composition/pattern issues (warn, not block).

### D-3 — `convert` gains a childless guard on downgrade

`entity.convert` already relocates per the target kind's `file_pattern` and preserves `id`. The one new rule: if the source's effective shape is `container` and the target's is `leaf`, the source must have **zero children** in the live graph.

- The check runs against a **synchronous reindex** (the codebase reindexes synchronously in `convert` already), then a graph query for edges where this node is the parent/container.
- On violation: `ValidationError` with `reason: "downgrade_not_childless"`, listing the blocking child ids. No `force` bypass for this guard — orphaning children is a data-integrity break, and D7 makes downgrade a deliberate, childless-only act. (`force` still governs the existing `if_version` optimistic-concurrency check only.)
- leaf→container and same-shape conversions are unaffected (no new constraint; a leaf has no children to orphan).

### D-4 — Bootstrap ontology declares `shape` on every kind

Each shipped kind in `bootstrap/ontology/*.yml` (and the mirrored `.a2kay/ontology/*.yml`) gains an explicit `shape:` matching its current `file_pattern`, so the D-2 consistency check passes with zero inference at runtime and the shipped ontology is the worked example of the model.

## Identity interaction (ADR 0032)

Under folder-primary identity, a leaf `074-slug.md` and a container `074-slug/README.md` both capture `id = 074` from the path. A shape-crossing convert that keeps the same `{id}` therefore keeps the same node identity, and because links are `[[kind/id|name]]` anchored, no inbound link changes. This is why convert is a local, id-preserving operation and needs no referrer rewrite (the referrer machinery was already removed in Change 5).

## Risks

- **Inference miss on an exotic pattern**: a pattern whose basename is static but which is not actually a container (unlikely in this ontology). Mitigated by D-4 declaring shape explicitly on every shipped kind, so inference only ever runs for out-of-tree authored kinds, and D-2 flags a declared/pattern disagreement.
- **Reindex cost on convert**: convert already reindexes synchronously; the childless query is one additional graph read. Convert is a rare operator act (CLI-only), so cost is a non-issue.

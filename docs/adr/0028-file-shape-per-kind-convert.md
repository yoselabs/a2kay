# ADR 0028 — File shape is per-kind (leaf/container); `convert` changes kind; downgrade iff childless

**Date:** 2026-07-03
**Status:** Accepted
**Y-statement:** In the context of an entity being either a flat leaf file or a container (folder + `README`), facing the choice between dynamic per-node shape (leaf-until-children), all-nodes-are-containers, or declaring shape per kind, we decided **shape is a property of the kind**, so to change a node's shape you change its **kind** via the `convert` verb (which relocates the file per the new `file_pattern` while **preserving the `id`**, so inbound id-links need zero rewrites), and **downgrade (container→leaf) is allowed only when the graph shows the container is childless** (a synchronous reindex keeps that check reliable), accepting that shape changes are per-type deliberate bulk migrations rather than automatic per-node events, because deterministic declared shape avoids churn, stable-ID ([[0026-everything-is-a-node-registered-kinds]] keystone) makes `convert`/promotion id-preserving and local, and filename-encoded shape (Hugo's `index.md` vs `_index.md`) is a documented single-character footgun.

## Context
"When a leaf gains children it must restructure into a folder" is the crux the user pushed on. With path-identity that would break every inbound link; with stable-ID it becomes a local relocation. So shape change is safe *because* identity is decoupled from path.

## Rejected
- **Dynamic per-node shape (leaf-until-children)** — churn: a node's path changes the moment it gains a child.
- **All-nodes-are-containers** (every file `README.md`) — folder explosion, editor full of identical `README.md` tabs, ugly `…/slug/README` ids; human-illegible.
- **Filename-encoded shape** — the Hugo footgun; shape lives in the schema, never the filename.

Full analysis: `docs/design/node-model-architecture.md` §2 D7.

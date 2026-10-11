---
id: 0031
title: Schemas are nodes (for storage), managed by dedicated verbs; v1 hand-authored ontology
statement: Schemas are stored as nodes in the .a2kay/ config tree and managed by dedicated verbs, never generic entity.create; v1 ships a hand-authored bootstrap ontology on a fixed meta-schema.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-07-03
---

# 0031 — Schemas are nodes (for storage), managed by dedicated verbs; v1 hand-authored ontology

## Decision

In the context of how the ontology (kind schemas) is stored and managed, facing the choice between pure `.yml` config, generic `entity.create(kind="schema")`, or nodes-for-storage with a dedicated management verb, we decided **schemas are stored as nodes** (frontmatter = structure: a `fields` JSON Schema + `composition` + `file_pattern`; body = usage prose) living in the **`.a2kay/` config tree** (out of the human content view), but **authored/managed via dedicated verbs, never generic `entity.create`**, with the **meta-schema as the fixed bootstrap axiom** and **v1 shipping a hand-authored bootstrap ontology** (management verbs — `create_kind`/`update_kind` with a `dry_run` flag — deferred), accepting the config-vs-content node-location exception, because uniformity and git-restorability argue for nodes while a schema's heavy nested frontmatter is genuinely messy to push through a content-shaped generic verb (validated), config-in-`.a2kay/` keeps the human content view clean ([[0027-structure-follows-cardinality]] legibility law), and a fixed ontology plus `intro` (which already exposes it) suffices for v1.

## Context

Reflexive "schemas are nodes" survived scrutiny for *storage* but failed it for *generic CRUD* — the schema frontmatter (a JSON Schema inside `fields`, plus `composition`) is unlike light content frontmatter. So: nodes for storage, dedicated door for authoring.

## Rejected

- **Generic `entity.create(kind="schema")`** — validated as messy (heavy nested frontmatter through a light-content verb).
- **Top-level `schemas/` folder in the content tree** — clutters the human view.
- **Pure `.yml` config, not nodes** — loses uniformity/self-hosting.

## Note

This is a deliberate **exception** to "nodes live in the content tree": schema-nodes live in the `.a2kay/` config tree. Flagged in `docs/design/node-model-architecture.md` §7. Full analysis: §2 D9.

## History

- 2026-07-03: decided (owner). Schemas are nodes for storage, dedicated verbs for authoring; management verbs deferred.

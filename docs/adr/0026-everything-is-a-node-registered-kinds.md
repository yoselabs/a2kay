---
id: 0026
title: Everything is a node; all registered kinds (light↔heavy), no loose docs
statement: Every .md concept file is a node of a registered kind, heavy or light; there are no loose documents, and a new document type needs cheap kind registration.
concerns: [node-model]
status: accepted
decided_by: owner
updated: 2026-07-03
---

# 0026 — Everything is a node; all registered kinds (light↔heavy), no loose docs

## Decision

In the context of how a2kay classifies every markdown file in a vault, facing the choice between OKF-style loose free-`type` documents versus a fully-registered typed ontology, we decided **every `.md` concept file is a node of a registered kind**, where kinds range from *heavy* (`project`, `research`) to *light* (`purchase_list`, `note`) and light kinds simply have few fields and a flat `file_pattern`, accepting that a new document type requires (cheap) kind registration, because tools, UI, and validation must be able to trust that every node has a schema — leniency (unregistered types) is a documented silent-failure graveyard (Dataview type coercion, Obsidian 1.9), and flexibility is bought with cheap light kinds, not by escaping registration.

## Context

The dogfooding eval + OKF exploration surfaced the tension between strictness (nothing untracked, tools can depend on schemas) and human ergonomics (a 3-file trek project shouldn't grow bespoke folders). Loose docs solve ergonomics but sacrifice the strictness the user explicitly requires.

## Rejected

- **Loose free-`type` docs (OKF)** — no registry, any string type; rejected because everything must be queryable/schema-backed.
- **Folder-per-kind rigidity** — rejected on human-legibility ([[0027-structure-follows-cardinality]]); light kinds sit flat.

Full analysis: `docs/design/node-model-architecture.md` §2 D2. Prior ADRs 0001–0025 live in the K project vault (`Projects/136-a2kay/decisions/`).

## History

- 2026-07-03: decided (owner). Every concept file is a node of a registered kind; no OKF-style loose docs.
- ADRs 0001–0025 live in the owner's project vault (`Projects/136-a2kay/decisions/`), outside this repo.

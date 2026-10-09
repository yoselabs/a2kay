# ADR 0045 — Seven domains, one set of names for tests and code

**Date:** 2026-10-09
**Status:** Accepted (owner, 2026-10-09: the seven names, for tests and code). The test side is
applied in `tests/usecases/`; the code side moves one domain at a time by later changes.

**Y-statement:** In the context of a codebase split by technical layer (`core`, `services`,
`routers`, `wire`, `cli`…), where only 34% of import edges stay inside a package, and a new
use-case test layer that needed its own grouping, facing the owner's wish to name and split tests
and code the same way, we decided on **seven domains named by what the code is about:
`entities`, `index`, `attachments`, `jobs`, `history`, `owner` and `surface`, plus a `kernel`
in code only**. This is package by component (Simon Brown) inside one bounded context. The test
folders use these names now. The code moves into them one domain at a time, keeping layers
inside each domain. We accept 78 module moves, at least 49 cross-domain imports to cut over
time, and a rewritten import-linter stack.

## Context

- **Measurements.** The import graph has 155 modules and 640 edges. Scripts and output are in
  the session research. The share of non-kernel edges that stay inside a group:

  | split | edges kept inside |
  |---|---|
  | current packages | 34% |
  | 10 noun domains | 44% |
  | 7 noun domains | 52% |

- **Breaking up further makes it worse.** Ontology alone keeps 11% of its edges, and entities and
  ontology share 35 edges, so they stay one domain.
- **Activity names fail as code domains.** The first test folders (orient, find, write, files)
  named activities. As code they hold the same modules as index, entities, attachments and
  surface, under misleading names: `write` would hold the `read` verb, and 45 edges run from
  find to write.
- **Use cases cross domains whatever the names are.** 21 of 39 features touch one domain under
  activity names, and 18 of 39 under noun names. The crossing is the nature of a use case, not a
  naming flaw.

## Decision

1. **Seven domains**, each defined by the specs it owns. The table is in `tests/usecases/README.md`.

   | domain | about |
   |---|---|
   | `entities` | the entity model, kinds and ontology; writing and validating entities |
   | `index` | search, the link graph and the derived stores built from the vault |
   | `attachments` | files held by entities: attach, read, inbox, projection |
   | `jobs` | the job runtime, scheduler and spoke, and the jobs a2kay ships |
   | `history` | git history, sync, audit, outside edits |
   | `owner` | the vault on disk and the server process: init, daemon, login item, bridge |
   | `surface` | how a client meets a2kay: MCP tools, resources, intro, errors, feedback |

2. **One name per domain everywhere.** It is the folder name in `tests/usecases/` and, once moved,
   in `src/a2kay/`. Verbs go in feature-file names inside a domain (`find_then_read`), never in
   folder names.
3. **Layers stay, inside and around the domains.** The target stack is
   `entrypoints (mcp, cli) > domains > verb framework | kernel`. Domains import the framework and
   the kernel, never an entrypoint. `surface` is split into the framework below and the
   entrypoints above.
4. **Domains depend one way.** An import-linter independence contract is added with today's
   violations in `ignore_imports`. Each later change removes some; none adds one.
5. **Order of the code move:**
   1. Packages already shaped as a domain: `services/search` with the graph and retrieval modules
      become `index`; `services/jobs`, `jobsdk` and `llm` become `jobs`.
   2. `surface` split into framework and entrypoints.
   3. `entities` with the ontology, and `wire.models` (1,192 lines that every domain imports)
      split per domain or kept in the kernel.

   Each step is its own OpenSpec change with `make check` green.

## Alternatives

| option | verdict | reason |
|---|---|---|
| Keep layers only (`core/services/routers`) | ❌ | Only 34% of edges stay inside a package. A change to one subject touches four folders. Top-level folders name the framework, not the product ("Screaming Architecture", Robert Martin, 2011). |
| Feature-Sliced Design | ❌ | Its own docs say it is for frontends. Its "feature" is a user action and its "entity" a business noun. We keep that one idea: use cases (verbs) sit above domains (nouns), so tests are named by verbs inside noun folders. |
| Vertical slices, one folder per use case (Bogard, 2018) | ❌ for code, ✅ for tests | Slices should share little, but here find and write share 45 edges through one model. Code slices would all import a shared core anyway. A feature file is a vertical slice, so tests already work that way. |
| Activity-named domains (orient, find, write, files…) | ❌ | Same modules as the noun split, with names that mislead in code. |
| Ten finer domains (ontology, search and graph separate) | ❌ | 44% against 52%. Ontology alone keeps 11%. |
| Bounded contexts | ❌ | a2kay is one context with one glossary. Seven contexts would claim seven models that do not exist. In DDD terms these are *modules* of one context (Evans, DDD Reference, 2015). We say "domain" because it is the plainer word. |
| Modular monolith with hard module contracts (Grzybek, 2019) | later | It is the destination. Strict entry-point contracts wait until the 49 cross-domain imports are cut. |
| **Package by component, seven noun domains** | ✅ | Highest share of edges kept inside (52%). Every product spec has one home, and the names work in both tests and code. |

## Consequences

- `tests/usecases/` folders are renamed now: find → index, write → entities, files → attachments,
  orient → surface. Thirteen capabilities change domain. No feature file moved.
- `src/a2kay` does not change in this decision. Each code move is its own change, in the order
  above, and starts by adding the independence contract.
- New code goes into the domain that owns its spec, even before the old code moves.
- `layer-contract`, `primitive-shelf` and `vault-remediation-process` are process specs and own no
  domain.

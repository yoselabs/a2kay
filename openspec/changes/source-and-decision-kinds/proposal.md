## Why

Migrating K's `Researches/`/`Projects/` folders surfaced a real ontology gap: neither
a bare narrative document nor the terse `statements`-only pattern (used for the
Companies/People pilot) can represent what those folders actually hold — atomic
findings, actual choices made, long-form reasoning, and a per-research bibliography of
40+ citations. Two shipped concepts are the wrong shape for two of these: `adr` is
named and scoped for software architecture decisions, not general choices (dosing
protocols, life decisions, etc.); and there is no kind at all for a citation you have
not ingested (most of a bibliography — you read *about* a paper, you don't possess it).
Both gaps block a lossless migration and were deliberately left open by prior design
(`evidence-strength-and-basis` D6: "kinds gain [strength] defaults as the ontology
matures" — this is that maturation).

## What Changes

- Add a new `source` kind: a thin bibliographic/citation reference (title,
  authors/origin, date, url/doi, one-line note). Ships in the kernel pack (generic
  enough to not be K-specific), top-level `Sources/{slug}.md` (kernel) / `Sources/{id}-{slug}.md` (k pack), a flat leaf file — not nested
  per-research, so one citation can be reused/evidence-linked across many research
  and project entities instead of being duplicated per owner. Declares
  `default_strength: corroborated` (the shipped `asserted < corroborated < documented`
  ladder), one tier below `artifact`'s `documented` — a citation you haven't
  personally ingested is weaker evidence than a document you possess.
- **BREAKING**: rename the `adr` kind to `decision`. Same mechanics (leaf,
  `{parent_path}/decisions/{n:04}-{slug}.md`, `title`/`status`/`date` fields, valid
  parents derived from composition) — only the name and `when_to_use` change, to
  describe a choice made in any domain, not specifically a software architecture
  decision. `project.yml`/`research.yml`'s `allowed_relations` entries update from
  `adr` to `decision`.
- No change to `statements`, `artifact`, or the evidence/basis derivation mechanism —
  this change only adds/renames kinds that participate in the existing, already-shipped
  machinery (`core/basis.py`, `generic-node-properties`).
- Out of scope: the actual Researches/Projects/ migration (separate, high-volume,
  later work); a dedicated verification/media-type split for `source` (interview vs
  paper vs webpage) — stays one generic kind until real content pressure justifies a
  split; any change to `person`/`company` `default_strength` (explicitly deferred by
  the parent design, not decided here).

## Capabilities

### New Capabilities
- `source-kind`: the `source` ontology kind — schema, file pattern, `Sources/`
  top-level placement, `default_strength: corroborated`, and its role as an
  evidence-link target.

### Modified Capabilities
- `bootstrap-ontology`: the shipped kind roster changes from 9 types (`note`,
  `project`, `research`, `adr`, `scoping_doc`, `timeline`, `artifact`, `person`,
  `profile`) to 10 (`adr` → `decision`, plus `source`); `project`/`research`'s
  `allowed_relations` entries rename from `adr` to `decision`.

## Impact

- `src/a2kay/bootstrap/packs/kernel/ontology/adr.yml` → renamed/rewritten as
  `decision.yml` (name, `when_to_use`; same fields/file_pattern/shape).
- `src/a2kay/bootstrap/packs/kernel/ontology/project.yml`,
  `src/a2kay/bootstrap/packs/kernel/ontology/research.yml` (and their `k`-pack
  overrides): `allowed_relations` entry `adr` → `decision`.
- New `src/a2kay/bootstrap/packs/kernel/ontology/source.yml` +
  `src/a2kay/bootstrap/packs/kernel/templates/source.md`.
- `openspec/specs/bootstrap-ontology/spec.md`: requirements naming `adr` (type count,
  ADR-nesting requirement, foundational-types list) need a delta reflecting the rename
  and the new 10th type.
- No runtime/graph code changes expected — kind identity is data-driven from the
  ontology YAML, not hardcoded (confirmed: no `"adr"` string literals found in
  `src/a2kay/*.py` outside the ontology YAML and tests). Test fixtures referencing
  `adr` as a type string will need updating (surfaced at implementation time).
- `docs/design/k-migration-readiness.md` mentions `adr` in prose; a docs touch-up, not
  a behavioral dependency.

## Context

Migrating K's `Researches/`/`Projects/` folders (up to 141 research folders, each
carrying `analysis.md` + `decisions.md` + `sources.md` alongside `README.md`) exposed
that the terse `statements`-only pattern proven on the Companies/People pilot cannot
represent this content without real loss: `decisions.md` conflates two different
speech acts (a graded research finding vs. an actual choice made), and `sources.md`
is a per-research bibliography with no ontological home at all.

This sits downstream of two already-shipped mechanisms this change deliberately
reuses rather than re-designs:
- `statement` + `evidence` + `basis` (`structured-knowledge-ingestion` steps 2-4,
  archived): a statement's `basis` derives from the strongest resolved `evidence`
  target's `strength`, ranked `asserted < corroborated < documented`
  (`core/basis.py::STRENGTH_TIERS`). `artifact` already declares
  `default_strength: documented`. D6 of that change explicitly left room for more
  kinds to gain a `default_strength` as "the ontology matures."
- `id-links` (archived): links are `[[type/id|name]]`, resolved exact-match by
  URI tail, pending-safe. A `source` reused across many citing entities needs no
  special handling here — it is just another linkable node.

Constraints: whole-tree `make check` (AGENTS.md §1); tests-first; the shipped
ontology is data-driven (kind identity lives in YAML, not hardcoded in Python) —
confirmed by grepping `src/a2kay/*.py` for `"adr"` string literals (none found outside
YAML/tests), so the `adr`→`decision` rename is a data change, not a code change.

## Goals / Non-Goals

**Goals:**
- Add a `source` kind occupying the `corroborated` tier of the existing strength
  ladder, living top-level (`Sources/`) so one citation is reusable across every
  entity that evidence-links it.
- Rename `adr` → `decision`, same mechanics, generalized name/`when_to_use` so a
  non-software choice (a research protocol, an operational decision) is not miscast
  as a software architecture record.
- Keep `project`/`research`'s `allowed_relations` pointing at the renamed
  `decision` type.

**Non-Goals:**
- The actual Researches/Projects/ migration — separate, later, high-volume work that
  consumes this ontology once it ships.
- Splitting `source` by media type (paper/interview/webpage) — stays one generic
  kind until real content pressure (a second shape that doesn't fit) justifies it.
- Changing `person`/`company` `default_strength` — explicitly deferred by the parent
  `evidence-strength-and-basis` design (D6 Open Questions), not decided here.
- Any change to how `analysis.md`-equivalent long-form content is preserved
  (`artifact`, unchanged) or how findings are extracted (`statements`, unchanged) —
  this change only adds the missing citation/decision containers those findings will
  link to.

## Decisions

### D1: `source` is a `leaf` type, not a `container`
A citation does not itself accumulate children (no sub-entities of a paper). It also
does not `supports_statements` — a `source` is cited *by* statements elsewhere, it
does not author its own findings. Keeping it a plain leaf (like `artifact`) avoids
giving it capabilities nothing in this design needs yet.
- *Alternative rejected:* `container` with `supports_statements` (e.g. to hold
  per-source annotations). No current use case; add later if real pressure appears —
  consistent with "kinds gain capabilities as the ontology matures."

### D2: `source` ships in the kernel pack, not the k pack
Bibliographic citation is a domain-agnostic concept (unlike, say, K's specific
folder-casing conventions). Shipping it in `kernel` means any vault gets it, matching
where `artifact`/`timeline`/`person` already live. The `k` pack MAY still override
`file_pattern` to add an `{id}-` prefix, matching how `k` already overrides
`company`/`person`/`research` for id-prefixed folders — this is a mechanical
override, not a new decision.

### D3: `decision` keeps `adr`'s exact mechanics; only the label changes
`file_pattern`, `shape`, fields (`title`/`status`/`date`), and the
composition-derived-parents behavior are all unchanged — only the type name and
`when_to_use` text change. This is deliberately the smallest possible change: the
`decisions/{n:04}-{slug}.md` shape was never software-specific, only its name was.
- *Alternative rejected:* keep `adr` for software-flavored decisions and add a
  parallel `decision` kind for everything else. Rejected — two kinds with identical
  mechanics and overlapping purpose is exactly the "artifact vs source" confusion
  this change is trying to avoid elsewhere; a decision is a decision regardless of
  domain, so one kind with a generic name is more honest than two kinds pretending to
  differ.

### D4: `source` and `artifact` stay distinct kinds (not merged)
They occupy different rungs of the already-shipped strength ladder by design:
`artifact` = content you possess (`documented`); `source` = a citation you may not
have ingested (`corroborated`). Because a statement's `evidence` is a list and
`basis` already takes the max across all resolved evidence (`structured-knowledge-
ingestion` D1, "best-evidence-wins"), a citation can be evidence-linked as a `source`
first and, if later ingested as an `artifact`, simply gain that second link — no
migration, no rewrite of the existing `source` link, `basis` upgrades automatically
on the next reindex. Merging the two kinds would either force every citation to
carry a (usually absent) projected body, or force every possessed document down to
the weaker tier — both wrong.
- *Alternative rejected:* rename/repurpose `artifact` to also serve as the citation
  kind (nullable projection). Rejected — collapses two real states (possess vs.
  merely cite) into one kind, losing the strength distinction the ladder exists to
  express, and conflates "documents I produced" (decks, SOWs — always artifacts,
  never citations) with "things I'm citing as evidence."

## Risks / Trade-offs

- **[`adr`→`decision` is a BREAKING rename]** any existing vault instance (including
  the real K-derived a2kay-vault, if it has created `adr` entities already) with live
  `adr` nodes or `allowed_relations` referencing `adr` needs re-indexing/renaming. →
  Mitigation: confirmed via `graph_validate_vault` that no `adr`/`decision` entities
  exist yet in `~/Workspaces/a2kay-vault` (only Companies/People migrated so far) —
  zero live data affected. Test fixtures using `type="adr"` will need updating at
  implementation time (found via grep, not yet enumerated).
- **[`source` with no ingested body is a permanently thin node]** most citations will
  never gain a backing `artifact`. → Accepted: that is the correct default state for
  most of a bibliography; `corroborated` honestly reflects "cited, not verified,"
  matching D-risk in the parent evidence-strength design ("honest under-claiming
  beats a guessed default that over-grades").
- **[Two visually similar leaf kinds — `source` vs `artifact` — could be confused by
  an authoring agent]** → Mitigation: the ingestion constitution (`.a2kay/
  constitution.md`) is the right place to state the distinction explicitly once this
  ships (a `## global` or `## statements` rule: "cite via `source`; only use
  `artifact` when the full document is actually ingested"). Not added in this change
  (constitution content is vault-local, human-gated per its own docstring) — flagged
  as a follow-up, not a task here.

## Migration Plan

1. Tests-first: bootstrap-ontology tests asserting the 10-type roster, the
   `decision` requirement scenarios (renamed from `adr`), and new `source`-kind
   tests (creation, field validation, `default_strength` resolution, evidence
   list-and-upgrade scenario).
2. Rename `src/a2kay/bootstrap/packs/kernel/ontology/adr.yml` →
   `decision.yml` (name + `when_to_use` only); update `project.yml`/`research.yml`
   `allowed_relations` (kernel + k packs) from `adr` to `decision`.
3. Add `src/a2kay/bootstrap/packs/kernel/ontology/source.yml` +
   `src/a2kay/bootstrap/packs/kernel/templates/source.md`.
4. Grep-sweep test fixtures for `type="adr"`/`"adr"` string literals; update to
   `"decision"`.
5. Real-vault read-only reindex (`KAY_VAULT=~/Workspaces/a2kay-vault`): confirm no
   `adr` nodes exist (expected, per Risks) and the new 10-type roster loads clean.
6. `make check` green whole-tree.
- **Rollback:** revert; no vault data is rewritten by this change itself (only the
  package's shipped ontology YAML and tests change).

## Open Questions

- Should `source` ship a `kind`-like sub-classification field (paper/interview/
  webpage/internal-doc) now, or genuinely wait for a second real shape? Leaning
  wait (D-Non-Goals), revisit once the Researches/ migration actually needs it.
- Exact wording for the constitution follow-up (source-vs-artifact authoring
  guidance) — deferred to whoever picks up that task, not blocking this change.

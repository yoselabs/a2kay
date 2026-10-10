# a2kay — Node-Model Architecture: Design & Decision Record

**Status:** Proposed (pre-implementation) · **Date:** 2026-07-03 · **Reviewed:** 2026-07-03 (adversarial pass, findings folded in — see §7)
**Purpose:** Capture the architecture a2kay converged on for its evolution from v0.1 toward a coherent, OKF-adjacent, files-canonical **node model**. Written to be **assessed adversarially** — every decision states *what*, *how*, *why*, and *the alternative we rejected and why*, so a reviewer can attack the reasoning, not just the conclusion.

---

## 0. How to read this / scope boundary

- Each load-bearing decision (§2) uses the format: **Decision · How · Why · Rejected (and why)**.
- **In scope:** the a2kay *engine* — MCP server + ontology + validation + derived graph + sync.
- **Out of scope (deliberately):**
  - The **UI** — a future Obsidian-like app is a separate downstream project. This engine must *serve* it (graph-aware, id-resolving), not *be* it.
  - **R152 "refound a2kay as a thin FastMCP overlay"** — a parked strategic fork. This design builds on **a2kit as-is** and does not resolve R152. The two must not entangle.
  - **Multi-backend** (Notion/Confluence storage) — future; noted only where it influences a decision (it strengthens D3).

### The single most important scoping fact

**~90% of this architecture already exists in the v0.1 codebase.** This is a set of **~6 targeted deltas**, not a rebuild:

| Decision | Existing module | Delta |
|---|---|---|
| files canonical + disposable graph | `services/graph_store`, `graph_indexer` | none — already the model |
| stable-id identity | `core/uri.py` + frontmatter id | **fix precedence:** the indexer keys on the *path-captured* id before frontmatter (`_id_for`, `graph_indexer.py:125`) — frontmatter must win, or an out-of-band folder rename re-keys the node |
| content-hash versioning | `core/version.py` | none |
| cardinality / composition | `core/schema.py` (required/allowed_relations) | repurpose for foldering + intent |
| foldering by file_pattern | `core/file_pattern.py` | none — `{parent_path}` already does it |
| shape change | `routers/entity.py` (`convert`) | add shape awareness |
| field validation | `services/validation.py` (custom) | **swap field layer → `jsonschema`** |
| schema store | `services/ontology_store.py` (`.yml`) | later: evolve to `.md` schema-nodes |
| sync / git | `services/sync.py` | add sync-gate validation |
| jobs / cross-cutting views | `services/jobs/*` | none |
| lean MCP surface | ~40 verbs across 6 routers today | consolidate to §3 (new `query`, auto-mint ids, one `sync`) — **Change 6** |

---

## 1. Context

- **v0.1 is built and working** (25 archived changes, full test suite, `make check` green). It is a2kit-native: verbs → routers → MCP/CLI/HTTP, DI providers, `@audited` middleware, DuckDB-backed graph/audit/search.
- **Trigger:** a live dogfooding eval (a raw slice of the real KB imported into `~/Documents/Kay`) exposed the real friction (frontmatter `name` vs `title`, path vs id), and an OKF-adoption exploration + a 5-stream research pass turned that friction into a coherent node model.
- **Carried constraints:** personal KB; edited through **three paths** (AI agents via API, a future own UI, and out-of-band Obsidian/VS Code/git); **human-legibility** is a hard requirement; Apache-2.0 / no AGPL.

---

## 2. Load-bearing decisions

### D1 — Files canonical, graph disposable

- **Decision:** markdown files on disk are the single source of truth; the DuckDB graph/index is a **derived, rebuildable cache** and **never a write target**.
- **How:** all writes go to files; `graph_indexer` derives nodes+edges; `admin.reindex` rebuilds the whole graph from files, deterministically.
- **Why:** portability, git-restorability, human/tool editability, zero lock-in. Recovery is always "reindex from files." Validated by org-roam (DB = "dual representation of plain text"), Obsidian ("Rebuild Cache" button), and Dendron (its tool *still works* after the company entered maintenance mode, *because* files are canonical).
- **Rejected:**
  - *DB-as-source-of-truth* (Logseq's DB version) — kills git/portability/universal-tool-access. The documented cautionary tale of this whole design space.
  - *Bidirectional coupling* (app writes files **and** mirrors them into the DB) — Logseq's write-amplification and flush/overwrite races. We keep the graph **strictly read-only-derived**.

### D2 — Everything is a node; all registered kinds (light↔heavy)

- **Decision:** every `.md` concept file is a **node** of a **registered kind**. Kinds range from **heavy** (`project`, `research`) to **light** (`purchase_list`, `note`). There are **no** unregistered "loose" docs.
- **How:** a file's kind resolves a schema; light kinds have few fields and a **flat** `file_pattern` (`{parent_path}/{slug}.md`).
- **Why:** strictness/determinism — tools, UI, and validation can *trust* that every node has a schema; nothing is untracked. Flexibility comes from **cheap light kinds**, not from escaping registration.
- **Rejected:**
  - *Loose free-`type` docs* (OKF-style "any string type, no registry") — rejected because the user requires everything queryable and schema-backed; leniency is a documented graveyard (Dataview's silent type coercion; Obsidian 1.9's silently-unrecognized values).
  - *Folder-per-kind rigidity* — rejected on human-legibility (D10); light kinds sit **flat**.

### D3 — The folder/path id is identity, numeric-canonical (the keystone)

- **REVISED 2026-07-04 (user decision, from real-KB data).** Earlier drafts made the *frontmatter* id authoritative. Dogfooding the real vault reversed this: the **folder name is the clean, canonical, human-navigated source of truth**, while the frontmatter `id` field is where drift actually accumulated (padding `85` vs `085`, prefixes `P095`, and genuine errors like `id: 42` in folder `052`). So identity is the **folder/path id**, and the frontmatter `id` is a **secondary, re-syncable field**, not the authority.
- **Decision:** identity is the **`{id}` captured from the file path**, **canonicalized** (an all-digit id keys on its unpadded integer form: `085` and `85` are one identity; a non-numeric id like a slug or `P095` is matched exactly). `kay://entity/{kind}/{id}` uses the canonical id. When a `file_pattern` captures no `{id}` (a kind keyed by slug only), identity falls through to the frontmatter id, then the slug.
- **How:** `_id_for` precedence is **path-capture → frontmatter → slug → stem**, each canonicalized. A **folder-vs-frontmatter disagreement** is a validation finding (`id_mismatch`): the **folder wins**, the frontmatter id is flagged for cleanup (comparison is on canonical form, so padding-only differences are *not* flagged — only genuine number/format drift).
- **Why the folder, not the frontmatter:** the human organizes and navigates by folders (Obsidian/Finder); the folder number is what they think in and keep consistent; the frontmatter id is invisible metadata that drifted precisely because nothing forced it to stay in sync. Crucially, the original concern that "path-identity breaks on rename" is narrower than it looked: a **slug** rename (`085-a2kay` → `085-a2kay-engine`) does **not** touch the `{id}` capture, so id-anchored links stay stable across the *common* edit; only a deliberate **renumber** changes identity — and a renumber *is* an identity change (correct behavior, not a bug). a2kay-created entities always write folder and frontmatter consistently, so the disagreement only arises in hand-authored/imported data, which import normalizes.
- **Tradeoff accepted:** an out-of-band folder **renumber** re-identifies the node (backlinks to the old number go pending). This is rare and deliberate; the user renumbers only intentionally. Multi-backend (future Notion, no folders) would revisit this, but is out of scope.
- **Rejected — frontmatter-primary** (the earlier draft; org-roam/Dendron UUID model). Sound in theory (survives folder renumbers), but it makes identity depend on the **messiest** field in the real KB, producing wrong identities (node keyed on `42` instead of folder `52`) and ~70 mismatches on real data. The folder is empirically the reliable key.

### D4 — id-canonical links; no export; single encapsulated MCP server

- **Decision:** links are stored on disk as `[[kind/id|name]]` — the kay:// URI tail as anchor, `name` as display sugar. Bare `[[id|name]]` is accepted and resolves only while globally unambiguous. **One representation.** No OKF path-link projection, no export to external tools.
- **How:** the resolver is **exact-match** (`kind/id`, bare `id`, or `title`) and **never auto-resolves ambiguity** — an ambiguous ref stays a pending edge surfaced for repair (v0.1's ADR 0006 posture, kept); the future UI is **graph-aware** (resolves anchor→node; path-on-hover is a free `node.path` lookup); `name` is re-synced by a scan.
- **Why:** the user wants a **single encapsulated experience** (own UI later), not interop with dumb external tools. Path-links only ever existed to feed such tools; with **no export**, they vanish → one representation, no two-copies problem. Bare ids **cannot** be the canonical anchor: ids are unique per **(kind, id)**, and the real KB already collides across kinds (project 136 / research 136; project 152 / research 152). Honest cost, stated: a rename still eventually touches N files — but as a *lazy, cosmetic* name-resync (a stale display name is not a broken link), never a mandatory atomic rewrite; interruption-safe and batchable, unlike path-link rewrites.
- **Rejected:**
  - *id-canonical + path-links generated at export* (the two-representation model) — rejected because no export is wanted; it would maintain a projection nothing consumes.
  - *path-links on disk for OKF-tool traversal* — rejected: no external tools; a graph-aware UI needs no path-links.

### D5 — Container-folders are pure organization, not nodes

- **Decision:** a folder that groups multiples of a kind (`Projects/`, `stages/`, `decisions/`) is **filesystem structure** — never an entity, node, or frontmatter.
- **How:** the same rule at **every level** (root `Projects/` for the same reason a project has `stages/`); folders appear inside `file_pattern`s.
- **Why:** human-legibility (D10); matches OKF's "subdirectories are organizational only, no cascade." A folder becomes a node **only** if it earns a self-document (`README`/`index` with real content).
- **Rejected:** *making every grouping a node* — over-noding; an empty container node carries no knowledge and clutters the graph.

### D6 — Cardinality / composition on the parent schema

- **Decision:** the **parent** kind declares its **composition** — how many of each child kind it has (`1` vs `n`). This one property drives **validation, foldering, and AI intent**.
- **How:** `project` declares `timeline: "1"`, `adr: 0..n` (a2kay's existing `required_relations`/`allowed_relations`; the cardinality vocabulary stays the existing `"1" | "0..1" | "0..n" | "1..n"` — **foldering keys on the max**: max=1 → flat file, max=n → folder baked into `file_pattern`, materializing on the first child — git doesn't track empty folders, so "eager" means "on first child"). The child-side `cardinality_per_instance_per_parent` (used by `timeline.yml` today) is **subsumed** by parent-declared composition — one knob, one place. `file_pattern` stays explicit/hand-authored; schema-load gains a **consistency check** (max=n child ⇒ pattern has a grouping segment; container kind ⇒ ends `/README.md`; max=1 ⇒ no per-kind folder). Auto-deriving patterns from composition+shape is a later nicety, not v1.
- **Why:** cardinality is the *single knob* that decides flat-vs-folder, and it reconciles the two hard constraints at once — **no chaos** (many-without-a-folder) and **no explosion** (single-with-a-folder, which is human-illegible). The relationship **direction** is always many-to-one (a child has one parent) so it's *never declared*; only the **count** varies.
- **Rejected:**
  - *Assume-all-many + auto-folder every kind* — folder explosion; "it destroyed my Obsidian" (D10).
  - *Assume-all-single* — chaos; multiples have no home.
  - *Dynamic fold-on-2nd* (flat single → move into folder when a 2nd appears) — **deferred to backlog**. Eager-by-cardinality is simpler and consistent; stable-id makes the dynamic move cheap, so it's a viable later nicety, not now.

### D7 — Shape per-kind (leaf/container); `convert` changes kind; downgrade iff childless

- **Decision:** file **shape** — *leaf* (flat file) vs *container* (folder + `README`) — is a property of the **kind**. To change a node's shape, change its **kind** via `convert`. **Downgrade** (container→leaf) is allowed only if the container is **childless** (graph-checked).
- **How:** `shape` declared in the schema; `convert` relocates per the new `file_pattern` and **preserves the id**; reindex is **synchronous** so the childless check is always reliable.
- **Why:** deterministic (shape declared, not runtime-inferred); **per-type, not per-node** — changing a kind's shape is a deliberate bulk migration (rare), never triggered by a single node gaining a child. Stable-id makes `convert`/promotion **id-preserving** (local, not a corpus-wide link break). Validated by SSG branch/leaf bundles.
- **Rejected:**
  - *Dynamic per-node shape* (leaf-until-children) — churn: a node's path changes the moment it gains a child.
  - *All-nodes-are-containers* (every file is `README.md`) — folder explosion + an editor full of identical `README.md` tabs + ugly `…/slug/README` concept-ids. Human-illegible (D10).
  - *Filename-encoded shape* (Hugo's `index.md` vs `_index.md`) — a notorious single-character footgun; **WARN** flagged by research. Shape lives in the schema, never the filename.

### D8 — Two-layer validation: JSON Schema (fields) + ontology rules (structure); save-time primary + sync-gate backstop + ratchet

- **Decision:** split validation. **Field values** → **JSON Schema** (library). **Ontology structure** (`file_pattern`, cardinality, composition, referential integrity) → a2kay's own rules. Hard gate at **write-time** (mediated writes) plus a **sync-gate** (out-of-band writes); **ratchet** legacy drift (baseline old, fail new). **Reads never block.**
- **How:** a kind's `fields` block *is* a JSON Schema, validated by `jsonschema`; the **meta-schema** (schema-for-schemas) is itself a JSON Schema; `sync` runs commit + validation with **no bypass** (a sync carrying new violations fails — fail-fast by explicit user decision; backups live below the app as Docker-volume snapshots, so a blocked sync endangers nothing); changing a schema triggers an inline drift scan.
- **Why:** JSON Schema is the robust, well-tooled standard for field types / nested objects / enums / formats — **don't reinvent it**. Ontology structure has *no* standard, so it stays custom (the moat). Save-time catches mediated writes (API/UI); the sync-gate catches **out-of-band** writes (agent raw edits, git merge, Obsidian) — the *same out-of-band bet* as D3. Ratchet because **no mature PKM hard-blocks every save** (it traps you mid-edit on legacy); strict-but-ratcheted gets compliance without nagging.
- **Rejected:**
  - *Warn-only* (v0.1's current default) — drift accumulates untracked; the user requires strictness so downstream tools can trust the schema.
  - *Block-every-save* — warned against by every mature system (Dataview/Obsidian-Linter friction); traps you mid-edit on legacy data.
  - *Whole-schema-as-JSON-Schema* — JSON Schema cannot express `file_pattern`/cardinality/relations; it is used **only** for the field layer and the meta-schema.

### D9 — Schemas are nodes (storage), managed by dedicated verbs (not generic CRUD); v1 hand-authored

- **Decision:** schemas are stored **as nodes** (files in `.a2kay/ontology/`), but authored/managed via **dedicated verbs**, never the generic `entity.create`. **v1 ships a hand-authored bootstrap ontology; management verbs are deferred.**
- **How:** a schema-node = frontmatter (structure: `fields` JSON Schema + `composition` + `file_pattern`) + body (usage prose). It lives in the **`.a2kay/` config tree** (out of the human content view). The **meta-schema** is the fixed bootstrap axiom.
- **Why:** uniformity + git-restorability (nodes) **without** the mess of pushing heavy, nested schema-frontmatter through a content-shaped generic verb (validated as messy). Config-in-`.a2kay/` keeps the human content view clean (D10). v1 defers management because a fixed ontology suffices and `intro` already exposes it.
- **Rejected:**
  - *Generic `entity.create(kind="schema")`* — validated as **messy**: a schema's frontmatter is heavy/nested (a JSON Schema inside `fields`, plus `composition`), unlike light content frontmatter. Storage-as-node is elegant; generic-CRUD authoring is not.
  - *Top-level `schemas/` folder in the content tree* — clutters the human view (violates D10).
  - *Pure `.yml` config, not nodes* — loses uniformity/self-hosting; we keep **nodes-for-storage**.

### D10 — The human-legibility law

- **Decision:** the on-disk structure must be comfortable for the **AI** *and* understandable by a **human** opening the vault in any editor — folders a human would build by hand, readable filenames, plain markdown.
- **Scope boundary (review-resolved):** the law covers **structure and text**, not tool-native navigation. Obsidian is a *read lens*, not a compatibility target: `[[kind/id|name]]` links are readable there but **not clickable**, and that is accepted — full Obsidian interop would sacrifice too much; the encapsulated experience (D4, the future UI) is the navigation surface.
- **Why:** the user edits out-of-band in Obsidian/editors; a structure optimized only for the AI ("folder per kind") destroys the human's mental model. This law is a **veto**: it kills folder-per-kind (D2/D6), all-containers (D7), and config-in-content (D9).

---

## 3. The MCP tool surface (lean, justified)

Sizing principle: **remote clients (claude.ai, no filesystem) need full CRUD tools; local agents (Claude Code, with filesystem) use the tools as the *guarded, enriched* path** — a tool earns its place only if it does something a raw file read/write can't.

**v1 core (~8 tools):**

```
   WRITE       create · update · delete · move
   READ        read · search · query          ← query folds list/backlinks/outgoing
   INTEGRITY   validate_vault · sync           ← sync hides git entirely (commit+validate+push+pull)
   ORIENT      intro                           ← also exposes the ontology
```

- `query` is a **structured filter**, not a query language: `query({kind?, parent?, backlinks_of?, outgoing_of?, where?})` compiling to safe DuckDB. The MCP tool schema *is* its self-description. No raw SQL/Cypher (injection + coupling).
- `sync` is **one** verb; git is fully hidden. Status is surfaced by `intro`.
- ids are **auto-minted on create and returned** → `next_id` unnecessary; forward cross-links use slug and bind via pending resolution.

**Separate, security-reviewed change:** `upload` · `download` — must enforce **path-sandboxing** (no traversal outside the vault), **size/type limits**, and **conversion sandboxing** (convert-md's pymupdf/markitdown parse untrusted binaries → isolated subprocess, resource limits, no network).

**Deferred (from MCP):** `create_kind` · `update_kind` — the *redesigned* dedicated verbs (with `dry_run`); v0.1's generic `ontology.register/update/delete_kind` come **off** the MCP surface until then. `convert` and `list_jobs` stay **CLI-surfaced** — bulk migration is an operator act, not an agent act (D7), so Change 3 builds the capability without widening the agent surface.

**Dropped:** `exists` · `next_id` · `backlinks` · `outgoing` · `list` · `validate_kind` · `validate_entity` · `status`/`commit`/`check` · (v1) `list_kinds`/`delete_kind`.

**Reality check (review finding):** v0.1 exposes **~40 verbs** across 6 routers. Getting from there to this surface is a real change with an owner — **Change 6** — not a footnote: per-verb disposition (MCP | CLI-only | dropped), the new `query`, ids auto-minted in `create` (today it *requires* `id|slug`; `next_id` dies), `synchronize` folded into `sync`.

---

## 4. Component decomposition — build vs library

| Component | Responsibility | Verdict | Rationale |
|---|---|---|---|
| MCP substrate | verb→MCP/CLI/HTTP, DI | **library: a2kit** | already ours; R152 is a *separate parked fork* |
| Field validation | type/nested/enum/format | **library: `jsonschema`** | the one clear swap — robust, tooled |
| YAML / frontmatter | parse+write, keep comments | **library: `ruamel.yaml` + `python-frontmatter`** | already in deps |
| Ontology rules | file_pattern, cardinality, composition, referential integrity | **build (small)** | no standard expresses it; the moat |
| Graph / index | derived nodes+edges, queries | **build thin on `duckdb`** | org-roam pattern; embedded, no server |
| Content-hash versioning | `if_version`, canonicalize | **build (trivial)** | SHA-256; exists |
| Link parser | `[[id\|name]]` → edges | **build (trivial)** | regex; exists |
| Conversion | pdf/docx/img → md | **library: convert-md (markitdown/pymupdf4llm)** | already in deps |
| Search/embeddings | chunk, embed, rank | **build on duckdb** | exists; keep unless it underperforms |
| Git sync | commit, detect out-of-band moves | **hybrid: shell-git / GitPython** | id-in-frontmatter makes move-detection trivial |
| Pre-commit / sync-gate | validate at commit boundary | **build (small)** | run validation on staged files |
| LLM (reconcile, enrich) | AI-at-sync, conversions | **library: a2kay/llm (claude-code-cli)** | exists |

Pattern: **build the ontology/graph moat, buy everything commodity.** Exactly one *new* dependency (`jsonschema`).

---

## 5. Patterns reused (research-sourced)

- **org-roam** — derived-index + id-in-frontmatter + rebuildable cache → *prior art for this exact architecture.*
- **Content-hash incremental reindex** (not mtime) — org-roam/Dendron/basic-memory.
- **JSON Schema** for the field layer; **ratchet validation** for schema evolution.
- **mem0 ADD/UPDATE/DELETE/NOOP reconciliation** — the shape for `reconciler.py` / AI-at-sync.
- **Karpathy LLM-Wiki** (`raw/` immutable vs `wiki/` synthesis; `index.md`/`log.md`) — a2kay is a *strict superset*; sharpen the `raw_signal`/`artifact` vs `note`/`research` line.
- **a2kit's own** — DI, `@audited`, page-tsv wire, canonical-name resolver.

---

## 6. Change sequence (proposal-ready specs)

Six independently-shippable OpenSpec changes. Each block below is scoped to be turned directly into a `/opsx:propose` **without needing this conversation** — goal, scope, tasks, acceptance, modules, dependency.

### Change 1 — `schema-composition-and-cardinality` (FOUNDATION)
- **Goal:** parent kinds declare *composition* (each child kind → cardinality); this one property drives foldering, AI intent, and referential validation (D5, D6, D10).
- **Scope:** formalize composition on `KindSchema` (confirm/extend existing `required_relations`/`allowed_relations`); foldering keyed on cardinality (`card-1` → flat, `card-n` → folder in `file_pattern`, materializes on first child); referential integrity — a composition referencing an unknown kind is flagged. **Resolve §7 items 5–6** (single-sided relation declaration; `on_create_emit` derived from required card-1 composition).
- **Tasks:** (a) composition on `KindSchema`; (b) cardinality→folder resolution in `file_pattern`/`_entity_helpers`; (c) referential check on schema load + on child-create (parent composition permits this child + count); (d) surface composition in `intro`; (e) subsume the child-side `cardinality_per_instance_per_parent` into parent-declared composition (migrate `timeline.yml`); (f) schema-load consistency check: `file_pattern` ↔ cardinality/shape (max=n ⇒ grouping segment; max=1 ⇒ no per-kind folder).
- **Acceptance:** first `card-n` child lands in the kind's folder; `card-1` stays flat; a 2nd `card-1` child is blocked; a composition referencing an unknown kind is reported by `validate_vault`.
- **Modules:** `core/schema.py`, `core/file_pattern.py`, `routers/_entity_helpers.py`, `services/validation.py`, `routers/meta.py`. · **Depends on:** none.

### Change 2 — `jsonschema-field-validation`
- **Goal:** field-value validation via **JSON Schema** (library), replacing custom type checks; define the meta-schema (D8).
- **Scope:** each kind's `fields` compiles to / is a JSON Schema, validated by `jsonschema`; the schema-for-schemas (meta-schema) is a JSON Schema; ontology-structure checks stay custom. **Resolve §7 items 7 + 9** (authoring shape — recommendation: `FieldSpec` compiles to JSON Schema, keeping ADR 0022 form metadata untouched; meta-schema ships in the package). Note: v0.1's severity machinery (`DEFAULT_SEVERITY`, `ALWAYS_BLOCK`) stays the enforcement vehicle until Change 4 formalizes the gate posture.
- **Tasks:** add `jsonschema` dep; `KindSchema.fields` → JSON Schema; route `_check_required_fields`/`type_coerce` through `jsonschema`; define + wire the meta-schema; keep `frontmatter_parse` always-block.
- **Acceptance:** field type/enum/nested-object violations reported via `jsonschema`; a malformed schema fails meta-schema validation; validation tests migrated/green.
- **Modules:** `services/validation.py`, `core/schema.py`, `pyproject.toml`. · **Depends on:** none (can go first).

### Change 3 — `shape-and-convert`
- **Goal:** leaf/container **shape** as a kind property; `convert` changes kind (+ shape), id-preserving; downgrade-iff-childless (D7).
- **Scope:** `shape` on `KindSchema`; `convert` relocates per new `file_pattern` keeping `id`; container→leaf allowed only when the graph shows zero children; synchronous reindex for the check.
- **Tasks:** add `shape`; extend `entity.convert` for shape-crossing (leaf↔container file relocation) preserving id (no link rewrites — id-links); childless guard via `graph.query`; audit.
- **Acceptance:** leaf→container relocates to `{slug}/README.md`, id + inbound links intact; container→leaf blocked if children exist, allowed if none.
- **Modules:** `core/schema.py`, `routers/entity.py`, `services/graph_store.py`. · **Depends on:** Change 1.

### Change 4 — `two-gate-validation`
- **Goal:** save-time (mediated) + sync-gate (out-of-band) validation with **ratchet**; reads never block (D8).
- **Scope:** write verbs validate on save (warn/block per severity); `sync` runs validation at commit (the gate); ratchet — baseline legacy drift, fail new; optional pre-commit hook for local out-of-band edits.
- **Tasks:** wire save-time validation into create/update; sync-gate validation in `services/sync.py` — **no bypass**: sync never commits with new violations (fail fast, by explicit user decision — data safety is handled below the app: Docker-volume backups; a blocked sync threatens nothing); ratchet baseline (known-drift set, stored in vault `.a2kay/` so it versions and travels with the vault — the *human* escape hatch is editing this baseline, never a force flag); pre-commit hook install; keep `read` un-gated.
- **Acceptance:** non-compliant mediated write caught at save (errors + schema); out-of-band edit caught at sync and **blocks the commit** (no force path exists); legacy drift baselined not blocking; reads of non-compliant nodes succeed.
- **Modules:** `services/validation.py`, `services/sync.py`, `routers/entity.py`, `routers/admin.py`. · **Depends on:** Change 2.

### Change 5 — `id-link-format`
- **Goal:** `[[kind/id|name]]` canonical links; frontmatter-id authority; name-resync scan (D3, D4).
- **Scope:** parser + resolver accept `[[kind/id|name]]` (canonical) and bare `[[id|name]]` (resolves only while globally unambiguous; ambiguity → pending edge, never auto-bound); indexer identity precedence flipped (frontmatter id over path capture in `_id_for`); path↔frontmatter id mismatch becomes a validation finding; a scan re-syncs stale display names. `admin.export_vault` (plain snapshot copy, exit-cost defense) is **not** the rejected export — it stays.
- **Tasks:** extend `_WIKILINK_RE` + resolver for `kind/id` anchors; flip `_id_for` precedence (frontmatter first); id-mismatch validation check; name-resync job/verb; **delete `entity.move`'s referrer-rewrite machinery** (`_rewrite_referrers`) — with id anchors a move touches zero links, so it's dead code (at most it becomes part of the optional display-name resync); docs.
- **Acceptance:** `[[research/152|R152 …]]` resolves by anchor; bare `[[152|…]]` with both project 152 and research 152 present goes **pending**, not misbound; an out-of-band folder rename keeps node identity via frontmatter id on reindex; name-resync updates display text without touching anchors.
- **Modules:** `services/graph_indexer.py`, `services/graph_store.py`, `services/validation.py`, a job. · **Depends on:** none.

### Change 6 — `lean-mcp-surface`
- **Goal:** land §3 — v0.1's ~40 verbs become ~8 MCP tools plus CLI-only operator verbs; the agent-facing surface gets small, self-describing, guarded.
- **Scope:** per-verb disposition table (MCP | CLI-only | dropped) covering every router; new `query({kind?, parent?, backlinks_of?, outgoing_of?, where?})` folding list/backlinks/outgoing/contains; `create` auto-mints ids and returns them (`next_id` dropped; mint scheme + the per-parent-id-spaces kill: **§7 item 8**); `synchronize` + status folded into one `sync`; `convert`/`list_jobs`/ontology CRUD → CLI-only.
- **Tasks:** (a) disposition table reviewed verb-by-verb; (b) `query` compiling to safe DuckDB (structured filters, whitelisted fields, no raw SQL); (c) auto-mint in `create`; (d) `sync` consolidation; (e) re-surface via `surfaces=`; (f) `intro` reflects the final surface.
- **Acceptance:** the MCP surface lists only §3's tools; `query` covers the dropped read verbs' use cases; `create` without an id succeeds and returns the minted id; `make check` green.
- **Modules:** all `routers/*`, `services/graph_store.py`. · **Depends on:** best **last** — it freezes the public surface after Changes 1–5 settle the semantics.

**Separate change:** `binary-artifacts` (`upload`/`download` — security: path-sandbox + size/type limits + conversion-sandbox). **Later:** schema-as-`.md`-node · dynamic-foldering · AI-reconcile-at-sync. **Not product features (user decision, 2026-07-03):** vault import/export — once the MCP surface is stable, ingestion from K happens via **ad-hoc scripts driving the tools** (frontmatter transforms, id remap for the cross-kind collisions, `[[title]]` → `[[kind/id|name]]` conversion); a packaged migrator only if ad-hoc proves painful. Sequence: wrap a2kay as a product → test against sample data → then import.

> Each change maps to decisions in §2 and tools in §3. A proposer should read §2 (the "why" + rejected alternatives) before writing scope, so the proposal defends the reasoning, not just the mechanics.

---

## 7. Coherence check

**No hard conflicts.** One **deliberate exception**, and the honest **open items**:

- **Deliberate exception:** "everything is a node in the *content* tree" (D2) vs "schemas are nodes in the *config* tree" (D9). Intentional — config ≠ knowledge; keeps the human view clean. Flagged so it doesn't read as an inconsistency.
- **Undissolved / to decide in-flight:**
  1. Schema-as-`.md`-node vs keep `.yml` + usage field — recommend phasing (`.yml` first).
  2. Sync-gate mechanism — git pre-commit hook (local) vs server-side commit validation; both, install/UX to design.
  3. This is the **engine**, not the UI — the boundary must hold or scope balloons.
  4. R152 (FastMCP refound) is **not** resolved here — kept separate on purpose.
  5. **RATIFIED (2026-07-03).** **Relation declarations are two-sided today** — `project.yml` allows `adr: 0..n` while `adr.yml` *also* requires `parent: project "1"`: the same fact declared from both ends, though D6 says direction "is never declared." Resolution: **parent-declared composition is canonical**; a child's allowed parents are *derived* (all kinds whose composition includes it); child-side `parent`/`of` entries go away — unless code inspection at propose-time shows they carry something extra (named frontmatter-ref edges). Owner: **Change 1**.
  6. **RATIFIED.** **`on_create_emit` duplicates composition** — `project.yml` both requires `timeline: "1"` *and* separately declares emit-timeline-on-create. Resolution: derive auto-emit from required card-1 composition; keep the field only as an override. Owner: **Change 1**.
  7. **RATIFIED: compile.** `FieldSpec` stays the authored shape (yml-friendly, keeps `widget_hint`/`display_priority`/ADR 0022 untouched) and **compiles** to JSON Schema for validation. (For the record: JSON Schema *does* tolerate annotations — `$comment` plus any unknown keyword is legal and ignored by validators — so a raw block was viable; authored-shape wins on churn and readability, not necessity.) Owner: **Change 2**.
  8. **RATIFIED: `next_id` dies; no id reservation.** Auto-mint = **per-kind, vault-global, sequential numeric** (K-compatible; fits `{id}-{slug}` patterns; human-legible per D10), minted **inside `create` under the write guard** (`@serialized_write`) — so concurrency needs no reservation, and forward links bind via pending resolution. The code comment reserving "per-parent id spaces in v0.2+" (`entity.next_id`) is **killed**: per-parent ids would re-break `kind/id` anchor uniqueness (D4). Owner: **Change 6** (mint) + **Change 5** (anchor invariant).
  9. **RATIFIED.** **Meta-schema location** — ships in the package (it validates vault-resident kind files on load), not in the vault. Owner: **Change 2**.
- **Backlog (decided-deferred):** dynamic fold-on-2nd; AI-reconcile-at-sync; multi-backend; **body-structure schema** (per-kind required/key headings — user idea 2026-07-03; validated by the custom ontology layer at the same gates, warn-first; the body is never JSON Schema's business, and `template:` already *seeds* the structure — this would *check* it).
- **Review pass (2026-07-03), findings folded in and user-ratified:** (1) bare-id link anchors were **ambiguous by construction** — ids are (kind, id)-unique and the real KB collides across kinds (136, 152) → canonical anchor is `kind/id` (D4, Change 5, ADR 0030 amended); (2) the indexer keys identity on the *path-captured* id before frontmatter, contradicting D3 → precedence flip in Change 5; (3) the ~40-verb → ~8-tool consolidation had **no owning change** → Change 6; (4) a sync-gate force-bypass was considered and **rejected by the user** — sync never commits with new violations (fail fast; backups are infra-level Docker-volume snapshots, so a blocked sync threatens no data); (5) child-side `cardinality_per_instance_per_parent` coexisted undeclared with parent composition → **one mechanism only**, subsumed in Change 1; (6) the D4-vs-D10 tension (id-links are dead links in Obsidian) resolved by the user: Obsidian navigability is **explicitly not a requirement** — D10 scoped to structure + text; (7) vault import/export are **not product features** — ad-hoc scripts over the MCP.

---

## 8. Research appendix (5 streams, 2026-07-03)

| Stream | Verdict |
|---|---|
| OKF adoption | **LOW** — single-team spec, 0 named adopters, HN "a standard, or just a folder?", still v0.1. Not a must-support target. |
| OKF tooling | Emerging but early (standalone `viz.html`, `okflint`, OKF Enforcer). Not depended upon — **no export** (D4). |
| Adjacent standards | Gravity is **Karpathy LLM-wiki + AGENTS.md + MCP _tools_** (resources are minority-consumed). Stable-ID-in-frontmatter is the universal convergence. |
| Files-as-DB pressure-test | **4/5 decisions SUPPORTED; validation REFRAMED** (→ ratchet/sync-gate, D8). Stable-ID is the keystone. Invest in: export resolver → *here, the UI's link-resolver* · migration tool · write-concurrency (`if_version`). |
| Karpathy "LLM Console" | **Not a real concept** (conflation of LLM-Wiki + 2023 LLM-OS). No pivot. a2kay already supersedes the Wiki. |

**Positioning (empirically grounded):** *a2kay = Karpathy's LLM-Wiki + a typed ontology + validation*, exposed through **MCP tools**, composing with **AGENTS.md**.

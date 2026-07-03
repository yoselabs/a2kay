## Context

`core/file_pattern.py` is the single source of truth for entity paths (ADR 0012 D8). `reverse_match(pattern, path)` compiles a pattern to a regex and extracts placeholder values; it is consumed by `graph_indexer._classify` (which kind/id a path is) and `reconciler` (orphan detection). Three defects, all found during the onboarding import of `~/Documents/Knowledge`:

- **A** `_to_regex` emits greedy `(?P<name>[^/]+)` for single-segment placeholders. In `{id}-{slug}` both groups are greedy and the `-` separator is ambiguous, so `id` eats up to the last hyphen.
- **D** literal segments go through `re.escape` with no `IGNORECASE`, so `README.md` ≠ `readme.md`.
- **E** `_classify` trusts frontmatter `kind` first (good), but its fallback iterates `schemas.items()` and returns the first match — dict-order dependent.

## Goals / Non-Goals

**Goals:**
- `{id}-{slug}` extracts the leading token as id regardless of how many hyphens the slug has.
- Casing variants of literal path segments still match (ingest real, messy vaults).
- Kind resolution is deterministic for any input, independent of schema registration order.
- No regression: every path that classified before still classifies; forward `resolve` output is byte-identical.

**Non-Goals:**
- Changing forward `resolve` / on-disk canonical form (still `README.md`).
- Auto-moving or renaming orphans (reconciler still reports, never mutates — ADR/spec unchanged).
- A general glob/path-matching DSL; placeholders stay `{name}` / `{name:width}` / `{*_path}`.

## Decisions

### D1 — Lazy single-segment captures (bug A)

`{name}` → `(?P<name>[^/]+?)` (was `[^/]+`). The `{*_path}` case is already lazy (`.+?`); width captures stay exact (`\d{N}`). With the pattern anchored (`^…$` and trailing literals like `/README.md`), a lazy leading group backtracks to the *minimal* match, so `{id}` takes the leading token and the following greedy-enough `{slug}` (also lazy but forced by the anchor) absorbs the remainder.

- *Why not "id = numeric only" (`\d+`)?* Too pattern-specific; ids are conventionally numeric but the engine is generic. Lazy is general and convention-agnostic.
- *Worked example:* `Projects/{id}-{slug}/README.md` vs `Projects/140-agent-bootstrap-and-discovery/README.md` → `id=140`, `slug=agent-bootstrap-and-discovery`. And `136-a2kay` → `id=136`, `slug=a2kay`.

### D2 — Case-insensitive compile (bug D)

Compile with `re.IGNORECASE`. Only literal segments are affected (placeholder classes are already case-neutral). a2kay keeps writing `README.md`; the tolerance is purely on the *read*/match side so foreign-cased files index instead of orphaning.

- *Why not normalize-on-import?* User decision: tolerant matching. It also fixes reconcile/orphan detection for any externally-edited file, not just the importer path.
- *Risk:* widens cross-pattern overlap marginally — covered by D3 + frontmatter-kind-first.

### D3 — Deterministic most-specific fallback (bug E)

When frontmatter `kind` is absent or its pattern does not match, collect *all* matching `(kind, captures)` and pick deterministically:
1. greatest total literal-character count in the pattern (most specific — most fixed structure), then
2. lexicographically smallest kind name (total-order tie-break).

`reverse_match` stays pure (returns captures or None); the selection policy lives in `_classify`. Frontmatter-`kind`-first is unchanged and remains the common path.

- *Why "literal-char count" for specificity?* A pattern with more fixed characters constrains the path more tightly; a path that satisfies it is a stronger signal than one satisfying a looser pattern. Cheap to compute (`len(re.sub(PLACEHOLDER_RE, '', pattern))`).

## Risks / Trade-offs

- **[Lazy changes some existing capture] → ** only affects multi-hyphen / multi-token segments, which previously parsed *wrong*; single-token cases are identical. Covered by regression tests over the existing patterns (project/adr/person/research/timeline).
- **[Case-insensitive false matches] → ** mitigated by frontmatter-kind-first + most-specific tie-break; add a test asserting two distinct-cased patterns still resolve to the intended kind.
- **[Specificity metric ties] → ** kind-name tie-break guarantees a total order, so resolution is always deterministic.

## Migration Plan

1. `_to_regex`: lazy single-segment group + compile flag `re.IGNORECASE`.
2. `_classify`: replace first-match fallback with collect-all + most-specific selection; add a small `_pattern_specificity(pattern)` helper.
3. Tests: multi-hyphen id, mixed-case README, multi-match determinism; re-run real-vault opt-in to confirm 114-gregg (`readme.md`) and 140 (multi-hyphen) now index.
4. Verify: full suite, a2lint, ty, strict-validate.

**Rollback:** revert the branch; classification is recomputed on `admin.reindex`, no persisted migration.

## Open Questions

- None blocking. (If a future kind genuinely needs a hyphenated id, the lazy heuristic would mis-split it; no such kind exists in the bootstrap pack, and an explicit `{id:width}` or a non-hyphen separator would disambiguate — out of scope.)

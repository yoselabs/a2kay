## Why

Onboarding a real-world vault surfaced three defects in how a2kay maps an on-disk path back to an entity (`core/file_pattern.reverse_match` + `services/graph_indexer._classify`). They silently mis-index or drop entities on import, which is unacceptable for a files-canonical PKM whose whole value is a correct, complete graph. All three were found together during the onboarding/experience pass and share the reverse-match/classify path.

## What Changes

- **Bug A — greedy `{id}` split (correctness).** Single-segment placeholders compile to greedy `[^/]+`, so `Projects/{id}-{slug}/README.md` against `140-agent-bootstrap-and-discovery` captures `id="140-agent-bootstrap-and"`, `slug="discovery"`. Only single-hyphen names parsed correctly. Fix: compile single-segment captures **lazily** (`[^/]+?`); with the trailing literal anchor, `{id}` minimally matches the leading token and `{slug}` absorbs the rest — `id="140"`, `slug="agent-bootstrap-and-discovery"`.
- **Bug D — case-sensitive filename literal (tolerance).** A pattern's literal `README.md` is escaped case-sensitively, so a foreign vault's `readme.md` matches no pattern and the entity is dropped as an orphan. Fix: compile `reverse_match` patterns **case-insensitively** so casing variants of literal segments still match. Forward `resolve` is unchanged — a2kay still writes the canonical `README.md`.
- **Bug E — order-dependent kind fallback (determinism).** When frontmatter `kind` is absent or its pattern does not match, `_classify` falls back to the *first dict-order* pattern that matches, so a path matching multiple patterns gets a nondeterministic kind/id. Fix: among matching patterns, deterministically pick the **most specific** (longest total literal-character length, i.e. fewest/narrowest placeholders), tie-broken by kind name. Frontmatter-`kind`-first remains the primary path.

## Capabilities

### New Capabilities
<!-- none: hardening existing classification behavior -->

### Modified Capabilities
- `graph-index`: add normative guarantees for entity classification — id/slug extraction is non-greedy (leading-token id), filename matching is case-insensitive, and kind resolution is deterministic (most-specific pattern, then kind name) when frontmatter does not decide it.

## Impact

- **Code:** `src/a2kay/core/file_pattern.py` (`_to_regex`: lazy single-segment captures + `re.IGNORECASE`), `src/a2kay/services/graph_indexer.py` (`_classify`: deterministic most-specific fallback). The shared `reverse_match` change also benefits `services/reconciler.py` (orphan detection) for free.
- **Behavior:** more paths now classify as entities (previously-dropped foreign-cased and multi-hyphen names index correctly); no path that classified before stops classifying. `resolve` (forward write) is untouched, so on-disk output is unchanged.
- **Risk:** case-insensitive matching slightly widens cross-pattern overlap; mitigated by frontmatter-`kind`-first and the deterministic most-specific tie-break. No data migration; re-running `admin.reindex` / `admin.reconcile` picks up the now-correct classification.
- **Verification:** new unit tests for multi-hyphen ids, mixed-case READMEs, and multi-match determinism; full suite + a2lint + ty + strict-validate green.

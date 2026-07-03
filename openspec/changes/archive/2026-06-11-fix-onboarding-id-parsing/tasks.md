## 1. file_pattern engine (bugs A + D)

- [x] 1.1 In `src/a2kay/core/file_pattern.py::_to_regex`, change the single-segment placeholder capture from greedy `(?P<name>[^/]+)` to lazy `(?P<name>[^/]+?)` (leave `{*_path}` `.+?` and width `\d{N}` as-is).
- [x] 1.2 Compile the reverse-match regex with `re.IGNORECASE` so literal segments (e.g. `README.md`) match casing variants; confirm `resolve` (forward) is untouched.
- [x] 1.3 Unit tests in `tests/core/test_file_pattern.py`: multi-hyphen id (`140-agent-bootstrap-and-discovery` → id=`140`), single-token (`136-a2kay`), and case-insensitive literal (`readme.md` matches `…/README.md`). Round-trip `resolve(reverse_match(...))` stability.

## 2. Deterministic classification (bug E)

- [x] 2.1 Add a `_pattern_specificity(pattern: str) -> int` helper (literal-char count = `len(PLACEHOLDER_RE.sub("", pattern))`) in `services/graph_indexer.py`.
- [x] 2.2 Rewrite the `_classify` fallback: keep frontmatter-`kind`-first; when it does not decide, collect ALL matching `(kind, captures)` and select by `(-specificity, kind_name)` (most specific, then lexicographic). Replace the first-dict-match return.
- [x] 2.3 Unit test: two patterns that both match a path resolve to the most-specific kind, and the result is identical regardless of schema registration order.

## 3. Verify

- [x] 3.1 Full suite — `uv run pytest` green (no regressions; new tests pass).
- [x] 3.2 `make a2lint`, `make typecheck`, `openspec validate fix-onboarding-id-parsing --strict` all clean.
- [x] 3.3 Re-run the opt-in real-vault check (`KAY_VAULT=~/Documents/Knowledge`) read-only and confirm previously-dropped entities (140 multi-hyphen, 114-gregg `readme.md`) now classify; record node-count delta.
- [x] 3.4 Update `~/Documents/Knowledge/Agents/Claude/project_136_a2kay.md`: bugs A/D/E fixed; only nothing left in the onboarding cluster.

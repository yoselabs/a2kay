## 1. Response model (tests-first)

- [x] 1.1 Add a test in `tests/routers/test_responses.py` (or inline in the verb test) pinning `ProfileSuggestResult` fields: `has_kernel: bool`, `current_kernel: str | None`, `identity_backlinks: list[...]`, `recent: list[RecentEntity]`, `kind_counts: list[KindCount]`, `staleness: ...`, `guidance: str`.
- [x] 1.2 Add `ProfileSuggestResult` (+ a small `BacklinkRef`/staleness sub-model as needed) to `src/a2kay/routers/responses.py`, reusing `RecentEntity` and `KindCount`; export in `__all__`.

## 2. Assembler helper (tests-first)

- [x] 2.1 Add `tests/services/test_discovery_profile_suggestion.py`: with a fixed vault (kernel + a few entities that link to the profile), `discovery.profile_suggestion(layout, graph)` returns the FULL kernel body (untruncated), lists the profile's backlinks as identity refs, populates `recent`/`kind_counts`, computes a staleness summary, and includes `guidance` naming `entity.update`. Separate case: no kernel → `has_kernel=False`, `current_kernel=None`, signals still populated, guidance offers `entity.create`, no raise.
- [x] 2.2 Implement `discovery.profile_suggestion(layout, graph) -> ProfileSuggestResult`: read `Profile/me.md` body in full (None when absent/stub via `_is_stub`); `graph.backlinks(uri.build("profile","me"))` resolved to source nodes (kind/id/title), capped; top-N recent via the existing mtime ranking; per-kind counts; staleness = kernel mtime vs newest node mtime; fixed `guidance` string. No LLM, no mutation.

## 3. The verb on MetaRouter (tests-first)

- [x] 3.1 Add `tests/routers/test_meta_suggest_profile.py`: `meta.suggest_profile()` returns the packet (delegates to the assembler), mutates nothing (kernel file unchanged; no graph nodes added), returns the full kernel, and degrades on no-kernel. Assert `suggest_profile` is registered on the `meta` router and on the MCP surface.
- [x] 3.2 Add `suggest_profile` to `MetaRouter`: `@a2kit.read()` + `@audited("meta.suggest_profile")`, `async def suggest_profile(self) -> ProfileSuggestResult: return discovery.profile_suggestion(self._layout, self._graph)`; add to the `tools` tuple.

## 4. Gate + decision sync

- [x] 4.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff check + ruff format + ty + a2lint + pytest, no carve-outs).
- [x] 4.2 Update ADR 0016: mark the `profile.suggest()` Phase-2 item DELIVERED (deterministic-assembly / Option A; Option B deferred). Update the a2kay backlog: flip the `profile.suggest()` entry to DELIVERED; note the identity layer is now complete.

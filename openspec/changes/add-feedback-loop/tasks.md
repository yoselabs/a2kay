## 1. Layout & envelope

- [x] 1.1 Add a `feedback_dir` path to `core/layout.py` resolving to `<vault>/.a2kay/feedback/` (vault-relative, git-committed, alongside the context overlay).
- [x] 1.2 Define the `FeedbackResult` response model in `routers/responses.py` (path, kind, ts, source_tool) with a typed MCP output schema.

## 2. Feedback store (service)

- [x] 2.1 Write `tests/services/test_feedback_store.py` first: writing a record produces a `.a2kay/feedback/<ts>-<slug>.md` with the envelope in frontmatter and prose in the body; two same-second reports get distinct filenames; the recent audit-window is embedded as a trail; empty/disabled audit still writes with an empty trail; the embedded trail carries only redacted audit fields.
- [x] 2.2 Implement `services/feedback_store.py`: `write(situation, friction, suggestion, kind, source_tool, instance, version)` → resolves a unique `<ts>-<slug>` filename, reads a recent bounded window of `AuditStore` rows for the instance, renders the trail, and writes markdown via `frontmatter_io`. Default `source_tool="a2kay"`, `kind="ux"`.
- [x] 2.3 Implement `list(kind=None, source_tool=None, since=None)` on the store: glob `.a2kay/feedback/*.md`, parse frontmatter, filter, return most-recent-first. Read-only.

## 3. Indexing exclusion

- [x] 3.1 Write a test asserting a feedback file under `.a2kay/feedback/` is excluded from the graph index and the search index (same class as `*.distilled.md`), and that a `meta.feedback` write does not re-index, does not update search, and publishes no `ChangeEvent`.
- [x] 3.2 Extend the indexer/search exclusion (`services/graph_indexer.py` + search indexer) so `.a2kay/feedback/` is skipped. Reuse the existing overlay-exclusion mechanism. *(No code change needed: the existing `.a2kay/` dot-dir skip in `iter_indexable` — shared by graph + search — and the watcher's `/.a2kay/` filter already exclude `.a2kay/feedback/`; the sink location was chosen for exactly this. Locked by the 3.1 tests.)*

## 4. `meta.feedback` verb

- [x] 4.1 Write `tests/routers/test_meta_feedback.py` first: an agent call persists one record and one `verb="meta.feedback"` audit row; a minimal call defaults `kind="ux"` and omits suggestion; the write is serialized.
- [x] 4.2 Add the `feedback` verb to `MetaRouter` (`@a2kit.write()`, `@audited("meta.feedback")`, `@serialized_write`), delegating to `feedback_store.write`; add it to the router's `tools` tuple. Docstring: call this when a verb/response was unhandy, confusing, or missing.
- [x] 4.3 Wire the `FeedbackStore` (with `AuditStore` read handle + layout) into `app.py` DI so `MetaRouter` receives it.

## 5. `admin.feedback_list` (CLI retrieval)

- [x] 5.1 Add `feedback_list` to `AdminRouter` as `@a2kit.read(surfaces=("cli",))` + `@audited("admin.feedback_list")`, delegating to `feedback_store.list`; add to the router's `tools` tuple. Assert (in test) it is absent from the MCP surface. *(Used `@verb.list_(...surfaces=cli)` to mirror `audit_log`'s tabular CLI exposure per design D5.)*

## 6. Connect-time pitch

- [x] 6.1 Extend the `_INTRO_PITCH` text in `app.py` to advise reporting friction via `meta.feedback`; keep it deterministic, no file I/O, and still overridable by `A2KIT_MCP__INSTRUCTIONS`.
- [x] 6.2 Update the discovery-handshake pitch tests to assert the pitch mentions `meta.feedback` and that the override still wins.

## 7. Surface invariant & full check

- [x] 7.1 Update `tests/test_mcp_surface_invariant.py`: add `feedback`/`meta_feedback` to `_FROZEN_LEAVES`/`_FROZEN_MCP_TOOLS` (12 → 13); confirm `feedback_list` stays off MCP.
- [x] 7.2 Run `make check` (lint + types + full test suite) green.

# Web UI structure and process review, 2026-11-12

Scope: ADR numbering, layering, Tailwind build, JS tests, app.js, call counts, kind guard, doc drift, beads.
Read-only review; nothing under src/ or tests/ touched. Ran `pytest tests/ui tests/routers/discovery/test_ui_needs.py tests/transport -n0`.

## Verdicts

| # | Area | Verdict |
|---|------|---------|
| 1 | ADR 0078 collision | FAIL: two files, one id, INDEX lists both |
| 2 | Layering / packaging | PASS (one doc gap) |
| 3 | tailwind.css drift check | PARTIAL: it is a test, it needs Node, nothing installs Node |
| 4 | JS tests | PARTIAL: fast, but the UI has no actor-level test and app.js is untested |
| 5 | app.js 980 lines | FAIL: one module, 40 top-level functions |
| 6 | Calls per page | FAIL vs 1-2 target; one real N+1 |
| 7 | No-kind-names guard | PASS, with two blind spots |
| 8 | Doc drift | FAIL: UI absent from README, AGENTS, architecture.md |
| 9 | Beads | PARTIAL: d824.6 and d824.8 state is stale |

## 1. ADR 0078 is two ADRs

Evidence:
- `docs/adr/0078-model-jobs-reserve-each-daily-attempt-before-calling.md`: front-matter `id: 0078`, added `9bb48690` (a2kay-g0wf.1, 2026-11-09).
- `docs/adr/0078-the-web-ui-is-a-read-only-owner-surface-over-the-same-verbs.md`: `id: 0078`, added `e2d01708` (a2kay-pc94, 2026-11-09). Same day, two branches, no merge-time check.
- `docs/adr/INDEX.md:19` (job-runtime) and `:87` (server) both list `[0078]`. Nothing in the gate rejects duplicate ids.
- Next free number: 0086 (max is 0085; 0001-0025 are absent from the directory, which is a separate question: archived or never written).

Who each "ADR 0078" reference means:
- Web UI, about 30 references: `src/a2kay/serve.py:499`, `routers/{graph:233,admin:92,ontology:166}.py`, `transport/{owner_api,ui_static}.py`, `core/ports.py:3`, `owner/daemon.py:117`, `mcp/server.py:498`, all of `src/a2kay/ui/*`, `tests/ui/*`, `tests/transport/*`, `tests/cli/test_cli_parity.py:80`, `tests/mcp/test_mcp_surface_invariant.py:65`, `tests/routers/test_admin_*`, the two `.feature` files, ADR 0082 (`:15`), beads pc94, bfxg, d824, zkhd, CONTEXT.md.
- Model jobs, 2 references only: `docs/adr/0075-...md:73` ("Model attempts obey ADR 0078") and `docs/adr/0080-...md:22` ("attempt limits (ADR 0078)").

Safe renumber (smallest diff, about 5 files): keep the web UI at 0078, move model jobs to 0086.
1. `git mv` the model-jobs file to `0086-model-jobs-...`; set `id: 0086` and the `# 0086 —` heading.
2. INDEX.md:19 becomes `[0086]` and the link path changes (keep the job-runtime group order).
3. Edit the two references in 0075:73 and 0080:22.
4. Grep commits and beads for the jobs one (`bd list` text "attempt"), and the g0wf bead notes; git history stays as it is.
5. Fix: add an index check to the `blueprint` or `lint` step: duplicate `id:` in docs/adr/*.md fails, and every file appears once in INDEX.md. Without it this recurs on every parallel branch.

## 2. Layering and packaging: obeys the contracts

- `a2kay.ui` is a real package (`ui/__init__.py`, docstring only, zero code) used as a directory handle: `serve.py:500` does `Path(ui.__file__).parent`. So "package of static assets" is accurate.
- Import-linter: the layer list in pyproject.toml:671-677 does not mention `a2kay.ui`, so the contract does not constrain it; it imports nothing, and only `serve` (entrypoint layer) imports it. Fine.
- `transport/owner_api.py` imports only `json`; `ui_static.py` only typing. Both sit in the `wire | transport` layer and import neither routers nor services. The callable that reaches the verbs is injected from `mcp/server.py:497 owner_api(c)`, in the entrypoint layer. This is the intended shape.
- docs/agents/architecture.md rows (lines 11-14) do not list `ui`, `ui_static` or `owner_api` (see 8).
- Image: `Dockerfile:74-75` `COPY pyproject.toml README.md /app/` and `COPY src /app/src`, so every file in `src/a2kay/ui` ships, `style.css` included. No Node in the image: correct, because it never builds.
- Wheel: pyproject.toml:177-178 `packages = ["src/a2kay", ...]`; hatchling includes non-Python files under a listed package, and `style.css` and the `.js` files are git-tracked. `.gitignore` does not exclude them. Nothing in `just check` actually opens a built wheel and requests `/ui/app.js`: `archive-verify` is a reinstall from lock, not a content check. Low risk, cheap fix: one assert in `tests/transport/test_ui_static.py` that every `UI.glob("*")` name matches `TYPES`, plus a `importlib.resources` check.
- Residual risk: `ui_static` finds files by `Path(ui.__file__).parent`, which fails in a zipped install. Irrelevant for the container.

## 3. tailwind.css: generated, drift-checked in the suite, Node not provisioned

- Source `src/a2kay/ui/tailwind.css`; output `style.css` (committed, minified). Build: `just ui-css` (justfile:173) runs `npm ci` if `node_modules` is missing, then `npm run ui-css` using `@tailwindcss/cli` 4.1.11 pinned exactly in package.json, `package-lock.json` committed, node 24.21.0 pinned in mise.toml:12. Network only at `npm ci`.
- Drift check: `tests/ui/test_style.py` rebuilds into tmp and byte-compares. It is part of `just test`, so it is in `just check`.
- Problem: `just check` never runs `just tools` (the only place `npm ci` lives, justfile:169). On this checkout `node_modules` is absent and `test_style` fails with "Tailwind is not installed". So the gate is red on any fresh clone until the owner has run `just tools`, and the failure arrives as a test failure, not as a prerequisite message like `beads-lint` gives ("run just tools", justfile:41).
- Reproducibility: pinned CLI plus lockfile gives byte-equal output on one OS; Tailwind scans sources for class names, so any JS edit that adds a class changes `style.css`. That is correct behaviour, and the test is what enforces it. Cross-platform byte equality is untested (lightningcss binaries are platform packages).
- Fix: add a `ui-css` precheck step ("node_modules missing, run just tools") or have `test_style` skip with a named reason only when `CI`-less; prefer a gate step that fails with the instruction. Also record the Node-needed fact in docs/agents/gate.md.

## 4. JS tests

- `tests/ui/_node.py`: every test spawns `node --input-type=module -e` per `js_map` call (timeout 60 s), asserts `shutil.which("node")`. So the suite needs Node, the same prerequisite as the tailwind test; mise installs it only through `just tools`.
- In the gate: yes, `just test` collects `tests/ui`. No `slow` marker used. Timings: none of the ui tests appeared in the slowest 8 (all under 0.8 s; the heaviest are setup/teardown in `tests/transport/test_ui_static.py` at about 1 to 1.6 s). Under the 3.5 s rule.
- Unrelated finding from the same run: `tests/transport/test_preimport.py::test_a_first_request_after_ready_imports_no_third_party_module` hit its 120 s subprocess timeout (120.03 s). That is 34x the 3.5 s rule, and the gate cannot be green on this machine until it is understood. Not a UI test, but it sits in the owner-API path (first request). Could be machine load from my parallel run; re-run alone before blaming code.
- Placement per AGENTS.md §2:
  - Pure functions under `tests/ui/test_<module>.py` mirror `ui/<module>.js`: correct (unit lane).
  - `app.js` (980 lines of DOM code, all rendering and routing) has no behavioural test; `test_app.py` greps it for HTML sinks and kind names (4 tests). Anything in it can break silently: routing, panels filling, the stale `navigation` guard.
  - Use-case lane: only the API is covered, `owner/read_the_vault_over_the_owner_api.feature` and `index/list_what_changed_lately.feature` (tag `@spec:owner-web-ui`). There is no feature for "the owner opens the page and sees X". Reasonable for static JS, but then the verbs the UI depends on (`ontology_ui`, `graph_activity`, `graph_kind_links`, `graph_overview`, `graph_walk`) are pinned only by router tests (`tests/routers/discovery/test_ui_needs.py`), not as an owner-API scenario. Fix: one scenario per view-critical verb in the existing owner feature, and a headless smoke (jsdom or `node` with a stub `fetch`) that boots `app.js` against canned replies and asserts a page paints. Cheap and it would also give the call count in 6 a test.

## 5. app.js structure

- One ES module, 40 top-level functions, about 15 views and all state in module scope: `view`, `model` (Map), `navigation` (counter used as a cancellation token), plus per-view closure state (`graphPanel` 55 lines of closures). Router is a 20-line if chain (`app.js:949`); the sidebar, home, triage, calendar, board, problems, graph, map, search and entity page all live in the one file. Entry: `app.js:975-980`.
- A new agent changing one view must read: the view function, `el()`, `paint()`/`navigation`, `model`, the matching pure module (panels, triage, calendar), humanize, look, and the CSS class names in `tailwind.css`/`style.css`. For the entity page that is `showEntity` (257), `fillPanels` (217), `graphPanel` (161), `drawGraph` (137), `panel`/`panelRow` (116-132), `fieldView` and `renderValue`, about 200 lines spread over four regions.
- Duplication: `graph.js` plus `drawGraph` in app.js (canvas), and a second drawing of the same data in `showGraph` (769) and `showMap` (819, 130 lines) with their own `svg` helper and `CLUSTER_FILL`/`TONE_FILL` palettes; `settled()` and `fill()/failed()` error handling written twice (problems and home); `(await api("graph_query", {type, limit: 200})).items || []` appears at 334, 713, 760; the `|| []` guard is repeated about 12 times.
- Dead code check: none found by reading; nothing flagged TODO. `kindmap.js` (232 lines, 14 tests) is only used by `showMap`; the epic ticket d824.8 is still open, so it is live.
- Fix: split by view into `ui/views/*.js` (entity, home, triage, board, problems, graph, map, sidebar), leaving `app.js` as router and shared helpers (`api`, `el`, `paint`). `el`, `paint`, `api` need exporting from a `dom.js`. Each view then has a size a model can hold in context. Do this before d824.8 grows `showMap` further. AGENTS.md says every change goes through grill, spec, tickets; this is a refactor ticket under d824.

## 6. Owner-API calls per view (target was 1-2)

| View | Calls on load | Notes |
|------|---------------|-------|
| Shell (every page load) | `ontology_ui`, `meta_intro` (plugins), one `graph_query` per queue kind for the triage badge (`app.js:309`, `limit:0`) = 2 + Q | Q = kinds with a `ui.queue` hint. Sidebar folders add 1 `meta_intro` per opened plugin and group, plus one `graph_query` per opened kind (limit 200). |
| Entity | `entity_read` + one `graph_query` per panel with a query: one per incoming kind (`panels.js:63`), `contains` for containers, `linked_from` = 1 + (incoming kinds + 1 to 2) | Each panel is its own round trip; `graph_walk` only on "Show graph" click. A kind with 6 incoming kinds makes 8 calls plus the shell's 2 + Q. |
| Home | `graph_activity`, Q queue queries, `originTitles` (one `graph_query` per distinct origin kind, limit 200, in a serial `for ... await` loop, `app.js:334`), `graph_recent`, `/healthz`, `admin_health` = 5 + Q + K | `askQueues` runs again here although the shell just ran it (badge count): duplicate Q calls. |
| Triage | Q queues + `originTitles` K + `graph_recent` at `app.js:418` | Same duplicate. |
| Problems | `graph_validate_vault`, `graph_doctor`, `admin_health`, `admin_history_status`, `graph_pending`, `admin_list_jobs`, then `admin_job_status` per job (`app.js:535`), `admin_instance_info`, `/healthz` | The only real N+1: jobs count J, J extra calls. |
| Graph / Map | `graph_activity` + `graph_kind_links` (+ `graph_overview`); the map fires `graph_kind_links` again per month step (`app.js:917`) | Month playback: one call per frame. |

Verdict: the 1-2 target holds for the API's own design (one verb per view) but not for what shipped. Fixes, in order of value:
1. Cache `queues` results for the session and share between badge and views (removes Q duplicates).
2. `originTitles`: replace with `entity_read refs` or a verb that returns titles of a ref list (ADR 0074 `read takes refs`); today it downloads up to 200 rows per origin kind to find a few titles.
3. Entity page: one `graph_query` with `backlinks_of` grouped by kind (the verb could return the group) instead of one per incoming kind.
4. `admin_list_jobs` should return the status fields `admin_job_status` returns, or accept a batch.
5. Test: the stub-fetch smoke from section 4 counts calls per view and asserts a ceiling.

## 7. The "no script names a kind" guard

- Holds. `tests/ui/test_app.py::test_no_ui_script_names_an_installed_kind` builds a real vault, takes every installed kind from `ontology_ui`, and strips comments and strings; `_names` also flags properties spelled as a kind. I grepped all `src/a2kay/ui/*.js` (except `markdown-it.js`) for the kinds `task project call person note meeting research stage idea decision source claim action_item conversation`: no hit except false positives (`class: "call"` CSS name at `app.js:402,442,447`, the `stage` readiness field of `/healthz` at `app.js:553`, `kind.name`).
- Blind spots:
  1. It tests kinds installed in the default build. A plugin kind that is not installed in the test vault (or a future one) is not covered; the guard only proves "no existing kind".
  2. The guard allows `stage` by exclusion (test_app.py comment: readiness field, ADR 0083). Any kind later named like a common word (`list` is already excluded by regex on members, and `call` and `note` are English words) will cause either a false alarm or a silently exempted word.
  3. It does not cover `index.html`, `tailwind.css` or `style.css`: a kind-named CSS class (`tone-task`) would pass. `app.js:402 class: "call"` is a CSS name that reads like the kind `call`; rename to `group` to remove the ambiguity.
- Also a name the UI does hard-code: field and edge vocabulary (`derived_from`, `origin`, `status`, `when`) at `app.js:334,379,418`. `derived_from` is a property name, not a kind, but it is an ontology convention the model does not declare. Worth an ADR 0082 note: either hint it (`ui.origin`) or accept it as a core field.

## 8. Doc drift

- `README.md`: no mention of the UI, `/ui/`, or port 7842 (grep returned nothing). A user cannot learn the UI exists from the README.
- `AGENTS.md` and `docs/agents/architecture.md`: no mention of `ui`, `owner_api`, `ui_static`; the architecture table (lines 11-14) lists layers only. It should say: `a2kay.ui` is static assets outside the layer DAG, imported by `serve` only; `transport/owner_api` and `ui_static` are transport adapters; no script names a kind (ADR 0082), no markup sinks.
- `docs/agents/gate.md` does not say Node is needed for the gate (tailwind test and the JS tests).
- `CONTEXT.md:911` "web UI" entry is stale: it lists "browse and search, the unfiled action items of calls, a board of tasks, recent changes, and a problems dashboard" and cites ADR 0078 only. Missing: calendar, graph, kind map, home dashboard, triage lanes, derived-from-ontology (ADR 0082 gets a mention only at CONTEXT.md:189). Also "ADR 0078" there is the right one.
- Port and tray: `src/a2kay/core/ports.py:10` `DEFAULT_PORT = 7842`, `menubar/app.py:83` "Open UI" exist (a2kay-zkhd closed, matches). Docs: `serve.py:209`, `__main__.py:168` name 7842; nothing in README or docs says how the owner opens the UI. ADR 0066 (container) does not mention that the UI is served on the same published port.
- Comment drift: `a2kay/ui/__init__.py:1` says the bundle is "`index.html`, `app.js` and `style.css`"; it is 13 scripts plus the vendored library. `ui_static.py`'s `TYPES` has `.svg` but there are no svg files.
- ADR 0078 item 6 says "no build step, no dependencies"; the epic d824 amended it for markdown-it, and Tailwind (a build step) is justified in `package.json` only. ADR 0078 itself was not amended. Amend it or add an ADR 0087 for "vendored library and a committed generated stylesheet".

## 9. Beads hygiene

- pc94 (closed 2026-11-10): close reason "shipped in PR 12 ... asks, board, action items, recent and problems views" matches the code; stories 1 to 6 are present. OK.
- bfxg (closed 2026-11-11): "All 7 tickets merged" matches; its description says "ADR 0082 (proposed, owner)", the ADR is now `accepted`; bead text is stale, harmless.
- d824 (open): children .1 .2 .4 .5 .7 .9 closed; .6 and .8 open.
  - `d824.6` (home dashboard with heatmap, growth, triage top, problems): all its acceptance criteria are met by `showHome` (heatmap and growth chart at `app.js:600-626,627-668`; triage top and problems at 650-667). It is open only because the bead was not closed. Close it, or write what is missing.
  - `d824.8` (global graph) is open and P3, but commits `3763a554`, `b92c10ff`, `222af43d`, `b351f226` (PR #57) all carry `(a2kay-d824.8)`: work landed on a P3 bead that carries the "kind map first, entity graph later" acceptance; the map (`showMap`, `kindmap.js`) and filtered graph (`showGraph`) both exist. Close it or split: "kind map" done, "entity graph filtered" done by `graph_overview`; decide what is left.
  - Commit `028926ce` and the migrations work (ba8o.66) are unrelated.
- Epic d824 still lists the owner decision "whether the review of an action item may be a write behind a confirm (changes ADR 0078 item 3)" as open; `app.js:346` says "view only"; consistent.
- Process findings: (a) PR #57 "map keeps a gap between big kinds" and commits `b92c10ff`, `3763a554`, `222af43d` are layout tuning under one P3 bead, 4 commits: AGENTS.md says "one ticket per commit"; there is no ticket for the tuning. (b) Same-day duplicate commit messages exist (`487bc70c` and `468af687`, `fdb8dc4a` and `e992f039` and `5ce4876c`), which looks like three rebased or cherry-picked copies of the same change in `git log --all`; harmless on main but check with `git branch --contains` that no stale branch is carrying UI work.

## Top actions

1. Renumber model-jobs ADR to 0086 (5 file edits) and add a duplicate-id check to the gate.
2. Make Node a visible gate prerequisite: a step that says "run just tools", not a failing test.
3. Split app.js by view; add a stub-fetch smoke test that boots it and counts calls per view.
4. Cut calls: share the queue result, replace `originTitles`, batch job status; target the entity page at 2 to 3 calls.
5. Update README, architecture.md, gate.md, CONTEXT.md web UI entry, amend ADR 0078 item 6; close d824.6 and d824.8.

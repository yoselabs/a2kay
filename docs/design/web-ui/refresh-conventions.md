# Web UI design: refresh against the repo as of 2026-11-08

The designs here (README, guardrails, design-a..d) date from 2026-10-04/05. Verdicts: **valid**,
**change**, **obsolete**. Facts only; nothing here is an owner decision. Sources: AGENTS.md,
docs/agents/*, tests/usecases/README.md, pyproject `[tool.importlinter]`, ADRs 0045/0048/0066/0067/0077.

## 0. What moved under the design

- `a2kay-8cb` closed: `EntityRead` already carries `links`, `link_counts`, `ancestors` (`wire/models.py`).
- No `src/a2kay/ui/`, no `ui` principal, no `ui` surface, no ChangeEvent for ontology writes yet.
- Docker shipped (`Dockerfile`, `compose.yml`, `/healthz` stages, `A2KAY_AUTH=network`); `make` and OpenSpec are gone.
- `[tool.importlinter]` has `include_external_packages = true` (guardrails §1 says it is off).
- `a2kay.mcp` is an entrypoint module; `a2kay.serve` is the top of the layers contract.

## 1. Milestones (README §5) -> one epic, tickets

OpenSpec "change per line" -> **obsolete** (ADR 0048). Becomes: grill-with-docs, then to-spec in the epic
bead (label `ready-for-agent`), then to-tickets; one ticket per commit, scenario first.
- 1 `entity-read-relations`: **obsolete**, done (`a2kay-8cb`). Gap left: ancestors/links are capped, check "edge filter on find".
- 2-4: still valid as tickets. 5-11: valid, retitled below. D1/D1a/D2 owner decisions: still valid, not re-opened here.

**Epic: "Owner browses and edits entities in a web UI served beside /mcp"** (needs the grill first).
`@spec:web-ui` is new: add it to the `surface/` row of tests/usecases/README.md in ticket 1 (the table maps
only existing specs). All scenarios `@owner`; they drive HTTP via a new STEPS.md phrase (two uses needed).

| # | ticket | lives in |
|---|---|---|
| 1 | UI calls run under principal `ui`, audit rows say `ui`, reads are read-only | `usecases/surface/open_the_web_ui.feature` + unit `tests/core/calls/test_call_context.py` |
| 2 | Cold first search is warm at boot; Cmd-K lex default; hits carry `node_uri` + title | `usecases/index/` (extend the find feature); a2kay-6x01.60 overlaps |
| 3 | Ontology type writes publish a ChangeEvent | `usecases/jobs/` (change-events spec) |
| 4 | `/ui` mounted beside `/mcp`; token, Host/Origin and `/healthz` unchanged | `usecases/surface/open_the_web_ui.feature` |
| 5 | Read an entity page: fields, body with resolved wikilinks, links by edge, mentions | `usecases/surface/read_an_entity_in_the_web_ui.feature` |
| 6 | Any type or malformed value renders; never a 500 | same feature (`@bug`-style sibling rows) + unit table for field kinds |
| 7 | Search from the palette, with type facets | `usecases/index/search_in_the_web_ui.feature` |
| 8 | Sidebar: `contained_in` tree with counts | `usecases/surface/browse_the_tree_in_the_web_ui.feature` |
| 9 | Edit fields and body; stale version re-renders with current values | `usecases/entities/edit_an_entity_in_the_web_ui.feature` (owner of the write rules) |
| 10 | Page follows vault changes (poll `changes(after_seq)`) | `usecases/jobs/` |
| 11 | MCP App transport (`ui_render`, `ui://`) | later epic, gated on the Claude Desktop check (README §5) |

Ticket 11 moves out: `tests/mcp/test_mcp_surface_invariant.py` and `tests/contracts/mcp_tool_list.snapshot.json`
pin the tool list; an app-only tool is a snapshot change plus ADR. Unit tests (htpy views, field table, markdown,
URL codec) mirror `src/a2kay/ui/` under `tests/ui/` and extend, not duplicate, the scenarios.

## 2. guardrails.md -> the real gate

| old check | now |
|---|---|
| `make check` + `css-check` | **change**: `uv run just check`. Hand CSS (README minor fork) means no css-check step at all. |
| Contract "ui reaches verbs only" | **valid**. Edit `[tool.importlinter]` in its own commit; plant an edge, see red (docs/agents/gate.md). Forbidden list must be refreshed: it names `a2kay.app`, `transport`, `bootstrap`, `mcp`; also add `a2kay.ui` to the frontmatter-owner contract's source list. |
| AST test for `starlette`/`duckdb`/`pathlib` imports | **change**: external packages are already in the graph, so `duckdb`, `fastmcp`, `mcp` bans are import-linter contracts. `pathlib`/`os`/`open(` stay an AST test (stdlib is not graphed). |
| Layer: add `a2kay.ui` to entrypoint tier | **valid**; `serve` imports it lazily, so the "web shell optional" contract keeps `core..jobsdk` out of it. |
| `[web]` optional extra + subprocess test | **change**: the image is one wheel with one extra set; an extra costs a deptry ignore and a 2 s fresh-interpreter test (over 3.5 s in the parallel gate, so `@slow`). Council already called it overkill; drop it. |
| `tests/ui/` contract tests (totality, invariants, crawl, XSS) | **valid**; totality seeds and crawl are in-process Starlette `TestClient`: keep each under 3.5 s (build one small vault in `tmp_path`). Real vault stays read-only. |
| `html5lib` strict parse, CSP header test, vendor sha256 | **change**: council deferred them; if wanted, adopt shelf `static-page-check` (page/pin/budget checks) over writing them. |
| SSE shutdown test, `@pytest.mark.net` | **valid only if SSE**; poll (F4) needs none. If kept: `net` + `subprocess` markers; a held-stream test measuring over 3.5 s needs `@slow` with the reason beside it, and runs in `just test-slow`, outside the gate. |
| Headless-browser test (htmx-over-tools probe) | **change**: precedent for slow is one line, `tests/transport/test_preimport.py:111`: `@pytest.mark.slow  # <reason>`. A Chrome test is slow, not part of `just check`; no browser dependency may enter the gate (deptry, CI shards). ADR 0067 bars real *models* only, not browsers. |
| `@pytest.mark.scenario` + spec-coverage parser | **obsolete**: Gherkin `@spec:` tags replace it (README §3 of usecases). |
| No real data | **valid**; fixtures use Acme/Contoso names and `tmp_path` vaults. `assert_page_invariants` no-path-leak check stays. |
| Lineage/change-report | **new**: read `.lineage/ranking.md` row before touching `routers/entity.py` or `entity_view.py`; run `just change-report` after. |

## 3. Deployment (ADR 0066)

- `/ui` mounts in the same `serve` process, so it inherits `/healthz` from second one (503 until ready), the
  agent-token gate and Host/Origin protection (`serve.py`). **Valid**: "parent Starlette app, Mount /ui".
- Container behind the MCP gateway runs `A2KAY_AUTH=network`: the gateway's login is the only boundary, so `/ui`
  is open to whoever passes it, including writes. "Localhost, no auth now" -> **change**: two postures, the Mac
  menubar server (tokened, loopback) and the container (network mode). A browser has no token for the first
  (`a2kay-bpfp`, P4, open, "not now"). Sensitivity (ADR 0077) is off by default; with it on, `ui` is a principal
  the gate must classify (CONTEXT.md lists the principals).
- Image: no asset step needed if CSS is hand-written and htmx vendored as committed files under
  `src/a2kay/ui/static/`; hatch ships the whole package (`packages = ["src/a2kay"...]`). Tailwind or Node would add
  a build stage and a gate step; the council already ruled both out. Dockerfile digest-pin and dockerfmt checks
  already run in `just check`; a new stage must pass them.
- Gate needs for hand CSS/vendored JS: none mandatory. Optional: a manifest/sha256 test (local, ~40 lines).

## 4. Where code lives

`src/a2kay/ui/` (layout in guardrails §0 stays valid) as an **entrypoint** module, peer of `mcp`, imported lazily by
`serve`. Must satisfy docs/agents/architecture.md: surface layer parses input, calls verbs, formats output, no rules
(rules go in the owning layer; `services/entity_view.py` already builds the page data). The README "ui reaches
verbs through `UiVerbs`" still holds; routers, not services, are the allowed seam. Adding `a2kay.ui` to the layers
contract edits the map and enforcer together and needs an ADR (architecture.md "Changing a layer").

## 5. Vocabulary (CONTEXT.md)

- Add: `ui` principal; **web UI** (one name; not "viewer", "frontend", "dashboard"); **palette** if kept.
- UI heading "Relations" -> **conflicts**: a *relation* is a declared ontology arc, an *edge* its materialization.
  Use "Links" (grouped by `edge_type`), "Mentions", "Backlinks"; never "node" in UI text or code names.
- "View" is taken (`intro(view=)`, `services/entity_view.py`); name UI functions `render_*`/`page`, not `view`.
  "Page" is taken by paginated directory pages; call the screen an **entity page** only after a CONTEXT entry.
- "Fragment", "dispatcher", "widget", "sidebar", "breadcrumb" (use `ancestors`) are not in the glossary; add or avoid.
- Use `title`, `path`, `ref`, `type/id`; never "file" or "note" in UI strings (D2: entities, not files).

## 6. Shelf (check AGENTS.md §3 tests; `~/Workspaces/shelf/packages` exists)

| piece | verdict | test |
|---|---|---|
| `any-markdown` (wikilinks, code-span exclusion) | **adopt**; **evolve** with `to_html(resolve, html=False)` only after `ui/markdown.py` is shape-proven | DEEP, same rule as the indexer |
| `static-page-check` (page/pin/budget problems) | **adopt candidate**, when the deferred static checks return | verify STABLE before pinning |
| `event-bus` | **adopt** if ChangeEvent moves to it; do not drop `subscribe`'s return handle | returned-handle rule |
| `asgi-token-gate` | **skip** for now; cookie bootstrap = a2kay-bpfp, promote together then | no consumer shape yet |
| `async-scope` SSE evolve | **skip** unless SSE is chosen | trigger 2 only if the shutdown trap is hit |
| htpy components, htmx extension, vendor manifest | **skip/duplicate** | product or shallow |

## 7. Evidence on a2kay-p0h0.51 (facts only)

Supports ("ahead of single-user readiness"):
- `a2kay-p0h0.55` and `.48` open: complexity-budget and reliability opinions, both P1.
- `a2kay-p0h0.1` in progress since 2026-11-05 (daemon runs stale code after dependency change).
- `a2kay-6x01.57` in progress (cached vectors restored in bulk); `a2kay-pd3j` open (a 200 s test sets the suite floor).
- `a2kay-p0h0.67` open: 82 s start made the KB unreachable. `a2kay-ba8o.39` open: two writers (Mac and Sol), conflict behaviour unspecified.
- `a2kay-bpfp` P4 open: web links need a token; `a2kay-2lx` P3 open: web-UI research untracked, still the case today.
Refutes / neutral:
- Healthz and Docker beads (`a2kay-msca.6/.7`, `6x01.54`, `6x01.62`, `6x01.66`) closed; `/healthz` and restore drill exist.
- `a2kay-8cb` (web-UI prerequisite) closed; no open bead tracks the web UI itself; no `src/a2kay/ui/` code exists.
- ADR 0066 states the owner wants a2kay from phone and devbox, via the gateway, not a browser UI.

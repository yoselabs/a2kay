# Web UI — design A: minimal interface

One of three parallel designs ("design it twice"). Constraint taken: **the fewest entry points,
each carrying the most leverage.** Inputs: `docs/research/web-ui-stack.md`,
`docs/research/mcp-apps-as-web-ui.md`, AGENTS.md §2, `docs/design/architecture-2026-09.md`.

Shape in one line: the module `a2kay.ui` is **two async functions over two extension slots**.
`render(view)` turns a typed view into an HTML fragment; `act(action)` (later) applies a typed
edit. Everything else — routes, the MCP App tool, SSE, shells — is an adapter outside the
module that parses its input into a `View` and wraps the `Rendered` it gets back.

## 1. Interface

```python
# a2kay/ui/__init__.py — the whole public surface
from a2kay.ui.kb import Kb                       # the verbs the UI may call
from a2kay.ui.view import View, Rendered, UnknownView, BadParams
from a2kay.ui.render import render               # entry point 1
from a2kay.ui.act import act, Action, Outcome    # entry point 2 (not in v1)

@dataclass(frozen=True)
class Kb:
    """The routers, and nothing under them. Built once per app from Components."""
    entity: EntityRouter
    graph: GraphRouter
    search: SearchRouter
    ontology: OntologyRouter
    @classmethod
    def from_components(cls, c: Components) -> Kb: ...

@dataclass(frozen=True)
class Rendered:
    html: Markup          # one fragment; no <html>, no transport attributes
    status: int           # 200 | 400 | 404 | 409 | 422
    title: str            # for <title> / host chrome

class View(ABC):
    """A page or fragment the UI can show. Frozen dataclass subclasses only.
    The class is its own codec: `route` + fields <-> a path string."""
    route: ClassVar[str]                        # "e/{type}/{id}", "search", "tree/{type}/{id}"
    @property
    def path(self) -> str: ...                  # "e/company/acme", "search?q=acme"
    @classmethod
    def parse(cls, path: str) -> View: ...      # inverse; raises UnknownView | BadParams
    @abstractmethod
    async def body(self, kb: Kb) -> Rendered: ...
    @classmethod
    @abstractmethod
    def example(cls) -> Self: ...               # fixture instance for the generic tests

async def render(view: View, kb: Kb) -> Rendered: ...
async def act(action: Action, kb: Kb) -> Outcome: ...   # Outcome = Redirect(View) | Rendered
```

v1 views (each a class in `a2kay/ui/views/`, listed once in `VIEWS`):

| class | route | verbs called |
|---|---|---|
| `EntityPage(type, id)` | `e/{type}/{id}` | `entity.read`, `ontology.describe`, `graph.link_spans` (new, `ui`) |
| `SearchResults(q, limit=20)` | `search` | `search` |
| `Tree(type, id)` / `Tree()` | `tree/{type}/{id}`, `tree` | `graph.query(parent=…, transitive=False)`, `graph.roots` (new, `ui`) |

**Invariants (held by `render`, so no view can skip them):**

- Enters `Call(principal="ui", verb=f"ui.{type(view).__name__}", read_only=True)` before
  `view.body`. Today a verb with no outer call resolves its own principal and lands as `cli`
  (`resolve_call` in `services/audit_middleware.py`) — silently wrong. `entered` lets the outer
  call win, so entering it here, once, is what makes every audit row and change event say `ui`.
- `read_only=True` makes the write scope refuse any write reached from a render. `act` is the
  only place that enters `read_only=False`.
- Output is transport-neutral: links are `<a href="/ui/{path}" data-view="{path}">`, emitted only
  by `link(view, text)`; no `hx-*` attribute, no executable `<script>`. Widget data (graph) rides
  as `<script type="application/json" data-widget="graph">`; behaviour lives in the shell.
- Markdown bodies render with raw HTML off (`MarkdownIt("commonmark", {"html": False})`).

**Ordering:** a view's verb calls run in its own order inside one `Call`; nothing is cached across
renders; a render either returns a whole fragment or an error fragment, never a partial one.

**Error modes:**

| cause | result |
|---|---|
| `View.parse` — no route matches | `UnknownView` → adapter answers 404 |
| `View.parse` — field won't coerce | `BadParams` → 400 |
| typed a2kay error inside `body` (not found, invalid, version conflict) | `Rendered` with the error fragment and the error's status — `render` maps it, the view never catches |
| untyped exception | propagates; the adapter's 500. Tests see it raw. |

## 2. Usage

**HTTP adapter** (`a2kay/ui_http.py`, an entrypoint-layer module, ~40 lines total):

```python
def ui_app(kb: Kb, bus: ChangeEventBus, shutdown: anyio.Event) -> Starlette:
    async def page(req: Request) -> Response:
        try:
            view = View.parse(req.path_params["path"] + _query(req))
        except UnknownView:
            return HTMLResponse(not_found_fragment(), 404)
        except BadParams as e:
            return HTMLResponse(bad_params_fragment(e), 400)
        main = await render(view, kb)
        if req.headers.get("HX-Request"):              # htmx boost: fragment only
            return HTMLResponse(main.html, main.status)
        nav = await render(Tree(), kb)                 # full load: inline into the shell
        return HTMLResponse(browser_shell(main, nav), main.status)

    return Starlette(routes=[
        Route("/events", sse(bus, shutdown)),          # see §4
        Mount("/static", StaticFiles(packages=[("a2kay.ui", "static")])),
        Route("/{path:path}", page),
    ])
```

Mounted as the research says: `Starlette(routes=[Mount("/ui", ui_app(...)), Mount("/", gated_mcp)],
lifespan=mcp_app.lifespan)`. The browser shell sets `hx-boost` on `<body>`, so every plain
`<a href>` and GET `<form>` in a fragment becomes a partial swap — fragments never mention htmx.

**A test** (no HTTP, no browser):

```python
def test_entity_page_lists_backlink(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    asyncio.run(c.entity_router.create(type_="company", frontmatter={"title": "Acme"}, slug="acme"))
    asyncio.run(c.entity_router.create(
        type_="person", frontmatter={"title": "Robin Vale"}, slug="robin-vale", body="Works at [[Acme]]."))
    out = asyncio.run(render(EntityPage(type="company", id="acme"), Kb.from_components(c)))
    assert out.status == 200
    soup = BeautifulSoup(out.html, "html.parser")
    assert soup.select_one('[data-section="backlinks"] a[data-view="e/person/robin-vale"]')
```

**MCP App transport** (after the spike; nothing in the module changes):

```python
@server.tool(name="ui_render", app=AppConfig(resource_uri="ui://kay/app.html", visibility=["app"]))
async def ui_render(path: str) -> dict[str, object]:
    out = await render(View.parse(path), kb)
    return {"html": str(out.html), "title": out.title, "status": out.status}
```

`ui://kay/app.html` is the same shell CSS plus ~30 lines that delegate clicks on `a[data-view]`
and submits on `form[data-view]` to `app.callServerTool("ui_render", {path})` and swap `<main>`.
The path string is the only contract between shell and server in both transports. `ui_render`
is registered by the adapter, not as a router verb, so `test_mcp_surface_invariant.py` (which
enumerates router descriptors) is untouched; a new test asserts its `_meta.ui.visibility` is
`["app"]`.

## 3. What the implementation hides

- The call context, principal, and read-only scope (above).
- Markdown → HTML: any-markdown `replace_wikilinks` rewrites `[[…]]` to `link(view)` using the
  targets the indexer already resolved (`graph.link_spans`, from the stored `source_span`s), so
  the page and the index cannot disagree and the UI never touches `RefResolver`/`GraphStore`.
- Typed fields: `ontology.describe` → each field classified into a UI-owned closed
  `FieldShape = Literal["link", "link_list", "enum", "date", "text", "object"]`. The ontology's
  `scalar` stays an open string (types are user data), so unknown scalars fall to `"text"` — the
  read stays total. One table `WIDGETS: dict[FieldShape, Widget]` renders a value; editing later
  adds the input for the same key, so display and form cannot drift.
- Relations: outgoing edges and backlinks grouped by `edge_type`, `contained_in` drawn as a
  breadcrumb rather than a list.
- Error → fragment + status mapping, by the error's effect category.
- The view registry: `View.parse` dispatches over `VIEWS`, matching `route` patterns.

Templating: **htpy**. Criterion: a misspelt attribute or a missing argument in a view is a
pyrefly error, not a blank in the page. Jinja would make the view layer the one part the checker
cannot see.

## 4. Dependencies and adapters

| seam | adapters | status |
|---|---|---|
| transport (`render`/`act` → caller) | HTTP (`ui_http`), MCP App (`ui_render`) | one real, one hypothetical until the spike; keeping it costs nothing because the output is a string |
| verbs (`Kb`) | in-process routers | one adapter — hypothetical. The second would be the `api` spoke jobs already use (LoopbackCtx); not built |
| live updates | SSE in `ui_http` only | one adapter |

- `Kb` holds routers, never stores. Enforced: an import-linter `forbidden` contract —
  `a2kay.ui` may not import `a2kay.services`, `a2kay.mcp`, or `a2kay.app` (except `ui.kb` for
  `Components`). `kb.entity._store` is already a ruff `SLF` error in `src/`.
- UI-only reads (`graph.roots`, `graph.link_spans`) are router verbs on a new **`ui`** surface.
  Today `_expose` filters against `("mcp", "api", "cli")`, so `surfaces=("ui",)` would yield
  `()` and the verb would mount nowhere without complaint. Required change: `_SURFACES` gains
  `"ui"`, `surfaces` becomes `tuple[Surface, ...]` with `Surface = Literal["mcp","api","cli","ui"]`,
  and `_expose` raises on an unknown name. `_descriptors_for(c, "mcp"|"api")` skips `ui` verbs
  by the existing rule, so the frozen twelve stay frozen.
- SSE (`/ui/events`): one `bus.subscribed(cb)` per connection, holding the unsubscribe handle in
  the response's `finally` (AGENTS §2: a returned handle is part of the contract). `cb` does
  `loop.call_soon_threadsafe(queue.put_nowait, event.uri)`; bounded queue, overflow → `resync`.
  The generator also waits on a `shutdown` event set by the lifespan teardown, and
  `uvicorn.run(..., timeout_graceful_shutdown=…)` is set — otherwise an open tab stalls every
  stop. v1 invalidation: any change → the shell re-requests the current `<main>` path and morphs.
- New dependencies: `htpy`, `mdit-py-plugins` (runtime); `pytailwindcss` pinned (dev). Vendored:
  htmx 4 + `hx-sse`, committed Tailwind output, own `app.js`.

## 5. Where things are added, and how forgetting fails

| add | where | forgetting it fails as |
|---|---|---|
| a view | one class in `ui/views/<name>.py`, listed in `VIEWS` | not listed → `test_views_registry` (walks the package, asserts every `View` subclass is in `VIEWS`); no `body`/`example` → abstract-class `TypeError` + pyrefly; route clash → registry test asserts unique routes |
| a link | `link(view, text)` only | a raw `<a>` without `data-view` → the crawler test |
| a UI-only verb | on its router, `@verb.read(surfaces=("ui",))` | a `ui` verb marked `write` → `test_ui_surface_is_read_only`; a typo'd surface → `_expose` raises at import |
| a field shape | `FieldShape` + `WIDGETS` | a new `Literal` member without a widget → `assert_never` in `classify`/pyrefly |
| an action (later) | one class in `ui/actions/`, listed in `ACTIONS` | same registry test as views |

Three generic tests carry most of the safety, written once:

1. **Every view renders its example.** Parametrized over `VIEWS`: `render(V.example(), kb)` on a
   seeded `init_and_build` vault returns 200, and `View.parse(v.path) == v` (codec round-trip).
2. **Crawler.** From `Tree()` and each example, follow every `data-view` to depth 2; each parses
   and renders non-500. Every `<a>` carries `data-view` or is external with `rel="noopener"`.
3. **Transport neutrality.** No rendered fragment contains an `hx-` attribute or a `<script>`
   whose `type` is not `application/json`. This is what keeps the MCP App path open.

## 6. Trade-offs — where leverage is thin

- **`act` is thin.** Edits differ per action (field form, body editor, move), so `Action` saves
  less than `View` does: shared are the call context, `version` passing and `version_conflict` →
  409 re-render of the form with `details={expected, actual}`. The edit form itself is per-action
  code. A Notion-style editor (Milkdown) needs a bundle step and inline styles — browser only.
- **One string contract carries a lot.** URL, htmx swap, MCP tool argument and test identity are
  all `View.path`. A codec bug breaks every transport at once — which is also why one round-trip
  test covers all of them.
- **Coarse live updates.** "Refetch `<main>` on any change" is cheap on localhost and wrong past a
  few edits per second; per-view dependency sets are the upgrade, not designed here.
- **Audit volume.** Every render emits one row per verb under `principal=ui` (reads are
  `@audited`). Accepted for v1; a `ui` principal makes them easy to filter or sample.
- **Two new hidden verbs** (`graph.roots`, `graph.link_spans`) — `graph.query` cannot list
  parentless entities, and nothing on a verb returns resolved wikilink spans.
- **Young pieces.** htmx 4.0.0 is five weeks old; fragments never name it, so a fallback to
  htmx 2 + idiomorph touches only the shell.
- **MCP App inline mode.** Claude's guidelines discourage drill-down inline; the app shell is
  fullscreen-only. The module does not care; the shell does.

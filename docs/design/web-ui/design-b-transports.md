# Web UI — design B: one view registry, two transports

One of three parallel designs. Framing: ports & adapters around the two transports the UI will
have — (1) browser over HTTP + SSE, (2) MCP App (`ui://` resource in a sandboxed iframe, an
app-only tool returning the same fragment). Facts are cited from
`docs/research/web-ui-stack.md` (WUS) and `docs/research/mcp-apps-as-web-ui.md` (MAP).

**Core idea.** A view is declared once, like a verb. A single in-process dispatcher, `Views`,
is the gateway: it takes an href (`/ui/<view>?<query>`), runs the view under principal `ui`,
and returns one HTML fragment. Both transports are thin adapters that move that href in and
that fragment out. The href is the codec for a view call. The browser follows it as a URL. The
MCP App passes it as the argument of the app-only tool. A view cannot be written for one
transport only, because one test renders every view through both adapters and asserts the
bytes are equal.

## Decision: the browser uses plain HTTP routes, derived from the registry, not tool calls

Sending the browser through `/mcp` `tools/call` would not give one gateway on the wire:

1. A browser cannot attach `X-A2kay-Token` to a navigation, `<a href>`, a form post or an
   `EventSource` (WUS §1c). `/ui` needs a cookie-gated shell route either way.
2. `tools/call` is JSON-RPC POST. The browser would lose GET: history, back button, deep links,
   middle-click, bookmarks. It would also have to unwrap HTML from JSON on the client.
3. SSE is not a tool call. Live updates would be a second channel regardless.

So the gateway is the **dispatcher**, not the wire. This is the pattern the repo already uses:
one `router.tools` tuple is turned into the mcp, api and cli surfaces by `verb_derivation`
("one declaration, many surfaces", design D in `architecture-2026-09.md`). The user's
"API gateway that mimics the whole tools idea" holds at the declaration level. Each view has a
name, a typed params model, a kind (read/write), a required example and a listing
(`Views.names()`). There is exactly one generic route, `/ui/{view}`. Nobody writes a
hand-made route.

**What "consistency across surfaces" buys, concretely:**

- **One href, one view call, on both transports.** A link copied from the browser is a valid
  `ui_render` argument. An agent can name a page, and either surface opens it.
- **Same bytes, same look.** One HTML string and one CSS file. One contract test covers both
  surfaces (AGENTS §2: "two backends behind one surface return the same types").
- **Same audit shape.** Principal `ui`, verb `ui.<view>`. Every nested verb's row shares one
  `trace_id`, so one page view is one trace.
- **Same refusals.** A read view runs read-only on both transports. The same `AppError` becomes
  the same error fragment.
- **No surface drift.** A view added once exists on both transports, and a view written for
  one transport only fails `make check`.

## 1. Interface

```python
# a2kay/ui/views.py — transport-free; imports neither starlette nor fastmcp
from markupsafe import Markup
P = TypeVar("P", bound=BaseModel)
W = TypeVar("W", bound="Versioned")

class Versioned(BaseModel):            # update/delete/move views carry the optimistic token
    version: str

@dataclass(frozen=True)
class Page:                            # what a view returns
    title: str
    body: htpy.Node
    touches: tuple[str, ...] = ()      # node URIs shown; drives live refresh

@dataclass(frozen=True)
class Verbs:                           # the only thing a view may call: in-process routers
    entity: EntityRouter; graph: GraphRouter; search: SearchRouter; ontology: OntologyRouter
    @classmethod
    def of(cls, c: Components) -> Verbs: ...

def read_view(name: str, *, example: P) -> Callable[[Callable[[Verbs, P], Awaitable[Page]]], View]: ...
def write_view(name: str, *, example: W) -> Callable[[Callable[[Verbs, W], Awaitable[Page]]], View]: ...
def create_view(name: str, *, example: P) -> Callable[[Callable[[Verbs, P], Awaitable[Page]]], View]: ...
# create has no version (optimistic-concurrency spec); a separate kind keeps `version` non-optional

@dataclass(frozen=True)
class Fragment:
    html: Markup                       # <section data-view=… data-title=… data-touches=…>…</section>
    status: Literal[200, 400, 403, 404, 405, 409, 423, 500]

class Views:                           # the deep module: the gateway
    def __init__(self, verbs: Verbs, views: Iterable[View]) -> None: ...
    async def render(self, href: str, *, method: Literal["get", "post"] = "get",
                     form: Mapping[str, str | list[str]] | None = None,
                     session_id: str | None = None) -> Fragment: ...
    def names(self) -> frozenset[str]: ...
    def example(self, name: str) -> tuple[Literal["get", "post"], str, dict[str, str]]: ...
```

The params type comes from `example`. pyrefly binds `P` from the example instance, so a view
function that takes a different params type is a type error. A view cannot be registered
without an example.

**Invariants**

- **I1. `render` never raises `AppError`.** It maps by effect category to a status plus one
  error fragment (input 400, auth/policy 403, not found 404, version conflict 409, lock 423,
  infra/bug 500), as `_error_wrap` does. Other exceptions propagate: they are bugs.
- **I2. One render = one call.** `render` enters `Call(principal="ui", verb=f"ui.{view}",
  read_only=(kind == "read"), session_id=…)`. Nested `@audited` verbs join it (outer call wins),
  sharing the trace and inheriting `read_only`. A call already in progress is a bug
  (`RuntimeError`): a view calls `Verbs`, never another view.
- **I3. Bad input is a fragment.** Unknown view 404; unparseable href or failed `model_validate`
  400 with field errors; GET on a write view or POST on a read view 405.
- **I4. Transport-neutral output.** No `<script>`, `on*`, `hx-*`, absolute URLs or render-time
  timestamps; behaviour only via the vocabulary below; every same-origin `href`/`action` parses
  to a registered view of matching kind (GET→read, POST→write). Checked by the contract test
  (§2), not at runtime.
- **I5. Deterministic.** Same vault state, same bytes; byte equality depends on it.

**The neutral hypermedia vocabulary.** Both client shells implement it. Fragments may use
nothing else:

| attribute | meaning |
|---|---|
| plain `<a href="/ui/…">`, `<form action="/ui/…" method>` | load the result into `#main`, then push history |
| `data-into="<region>"` on a link or form | load into that region instead of `#main`, with no history entry (used by tree drill-down) |
| `data-lazy="/ui/…"` on `<details>` | load into the element on first open (used by sidebar children) |
| `data-live` on a form input | submit 150 ms after input stops (used by the search widget) |

## 2. Usage

```python
# a view: a2kay/ui/pages/entity.py
@read_view("entity", example=EntityRef(type="person", id="1"))
async def entity_page(v: Verbs, p: EntityRef) -> Page:
    e = await v.entity.read(type_=p.type, id_=p.id)
    back = await v.graph.backlinks(uri=e.uri)
    return Page(title=e.title, body=entity_layout(e, back), touches=(e.uri, *[b.source_uri for b in back]))
```

**Transport 1, HTTP.** `a2kay/ui/http.py` is the only module that imports starlette.

```python
def ui_app(views: Views, layout: Layout, live: LiveFeed) -> Starlette:
    async def view(req: Request) -> Response:
        method = req.method.lower()
        form = await req.form() if method == "post" else None
        frag = await views.render(str(req.url.path) + "?" + req.url.query, method=method, form=form)
        if req.headers.get("A2kay-Fragment"):            # client load(): the fragment only
            return HTMLResponse(frag.html, status_code=frag.status)
        side = await views.render("/ui/tree")            # direct navigation: compose the full page
        return HTMLResponse(layout.document(main=frag, side=side, assets="linked"), frag.status)
    return Starlette(routes=[Route("/{view}", view, methods=["GET", "POST"]),
                             Route("/events", live.stream), Mount("/static", StaticFiles(...))])
```

This is mounted at `/ui` behind the cookie-and-Origin gate (WUS §1c). The gate also provides
CSRF protection for POST through `SameSite=Strict` plus the Origin check. Fragments carry no
CSRF token, which I5 requires.

**Transport 2, MCP App.** `a2kay/ui/app.py` is the only UI module that imports fastmcp.

```python
def mount_app(server: FastMCP, views: Views, layout: Layout) -> None:
    @server.resource("ui://a2kay/app.html")                 # fixed URI (MAP §6, templated-MIME quirk)
    def shell() -> str:
        return layout.document(main=None, side=None, assets="inline")   # CSS + kay.js inlined

    @server.tool(name="ui_render", app=AppConfig(resource_uri="ui://a2kay/app.html", visibility=["app"]))
    async def ui_render(ctx: Context, href: str, form: dict[str, str | list[str]] | None = None) -> dict[str, Any]:
        frag = await views.render(href, method="post" if form is not None else "get", form=form,
                                  session_id=ctx.session_id)
        return {"html": str(frag.html), "status": frag.status}
```

**The client** is one owned module, `static/kay.js`, about 80 lines. It implements the
vocabulary, history and focus. It has a port of its own, `load(href, form?) →
Promise<{html, status}>`, with two adapters of about 10 lines each:

- `load.http.js`: `fetch(href, {headers: {"A2kay-Fragment": "1"}})`.
- `load.app.js`: `app.callServerTool({name: "ui_render", arguments: {href, form}})`, then
  `.structuredContent`.

In the app, history is an in-memory stack, because there is no URL bar.

**The contract test** (`tests/ui/test_view_contract.py`):

```python
def test_every_view_renders_the_same_bytes_on_both_transports(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seed_fictional(c)                                    # Acme project, Robin Vale person
    views = build_views(c)
    http = TestClient(Starlette(routes=[Mount("/ui", ui_app(views, Layout(), LiveFeed.disabled()))]))
    server = FastMCP("t"); mount_app(server, views, Layout())
    for name in views.names():
        method, href, form = views.example(name)
        via_http = http.request(method.upper(), href, data=form, headers={"A2kay-Fragment": "1"})
        via_app = asyncio.run(_call(server, "ui_render", {"href": href, "form": form if method == "post" else None}))
        assert via_http.status_code == via_app["status"] == 200, name
        assert via_http.text == via_app["html"], name
        assert_neutral(via_http.text, views)             # I4: bs4 walk over tags, attrs, hrefs and actions
```

Two more tests pin the remaining invariants:

- `test_read_view_cannot_write`: a test-local read view calls `v.entity.update`. The result is
  a 403 fragment and the vault bytes are unchanged.
- `test_render_is_one_trace`: rendering the entity page leaves audit rows with
  `principal == "ui"` and a single `trace_id`.

## 3. What is hidden

Behind `Views.render(href) -> Fragment`:

- the href codec (parse and inverse)
- params validation
- view lookup and kind/method checks
- the call context, principal, read-only flag and trace
- the `AppError` → status → error-fragment mapping
- htpy components
- markdown → HTML: markdown-it-py with `html: False`; wikilinks rewritten through
  `any_markdown.replace_wikilinks` before render, resolved by a verb (below)
- the fragment root attributes (title, touches)

A view author sees only `Verbs`, a params model, `Page` and htpy. An adapter author sees only
`render`, `names` and `example`.

**Hidden surface.**

- `_SURFACES` becomes `("mcp", "api", "cli", "ui")`. `derive_descriptors` strips `"ui"` the
  same way it strips `"cli"`.
- UI-only read verbs are declared `@verb.read(surfaces=("ui",))`: tree children through
  `contained_in`, and a `graph_resolve` for wikilinks in the body.
- Surfaces govern only what is mounted on a wire. An in-process call needs no surface, so
  `"ui"` marks intent and keeps these verbs off mcp, api and cli.
- The actual rule, that views call verbs and never stores, is enforced by an import contract
  (§5).

## 4. Adapters

| seam | adapter 1 | adapter 2 | status |
|---|---|---|---|
| server: href in, fragment out | `ui/http.py` (Starlette route) | `ui/app.py` (`ui_render` app-only tool + `ui://` resource) | real: both are exercised by the contract test from v1 |
| client: `load(href)` | `load.http.js` (fetch) | `load.app.js` (`callServerTool`) | real once the app shell ships; until then the app side is test-only |
| chrome assets | `assets="linked"` (`/ui/static/…`) | `assets="inline"` (CSP-safe, MAP §2) | same `Layout.document`, two modes |
| live updates | `LiveFeed`: `/ui/events` SSE ← `ChangeEventBus` | none in v1; later an app-only `ui_changes(since)` poll that feeds the same client hook `onChanged(uri)` | one adapter, so the seam is hypothetical: no interface is fixed beyond `onChanged(uri)` |

`LiveFeed`:

- Keeps the unsubscribe handle from `bus.subscribe` (AGENTS §2).
- Emits `event: changed data: <uri>`.
- On each event, the client reloads the current href into `#main` if the URI is in the root's
  `data-touches`.
- Must end on the lifespan's shutdown event. An open stream otherwise blocks graceful shutdown
  (WUS risk 1).

## 5. Adding a view or verb the wrong way fails `make check`

Boot errors are not the enforcement posture (`architecture-2026-09.md`, "Rejected"). Every
mistake below lands as a type error, an import-contract failure or a failing test.

| mistake | caught by |
|---|---|
| a view with no example, or one whose function takes a params type different from its example | pyrefly: `P`/`W` are bound from `example`, which is required |
| a write view whose params have no `version` | pyrefly: `write_view` requires `W bound=Versioned` (`create_view` is the only exemption) |
| residual hole: `Verbs` hands out router objects, so `v.search._retrieval` reaches a store | nothing but the underscore; a ruff `SLF001` (private member access) scoped to `a2kay/ui/pages` would close it |
| a view (or page helper) importing a store, `services`, starlette or fastmcp | `lint-imports`: `a2kay.ui.pages` and `a2kay.ui.views` are forbidden those imports; only `ui.http` imports starlette and only `ui.app` imports fastmcp |
| a hand-written route next to `/{view}` | `test_ui_routes_are_exactly_view_events_static` |
| `hx-*`, `<script>` or `onclick` in a fragment; a link to a view that does not exist; a GET form aimed at a write view | contract test `assert_neutral` |
| a fragment that differs per transport (an absolute URL, a CSRF token, `now()`) | contract test byte equality |
| a read view that calls a write verb | runtime refusal by the write scope (inherited `read_only`), pinned by `test_read_view_cannot_write` |
| a UI-only verb that leaks onto MCP (`surfaces` without `"ui"`) | existing `test_mcp_surface_invariant.py` (frozen 12) |
| `ui_render` becoming model-visible | new `test_tools_list_model_visible_is_frozen_12`: `tools/list` filtered by `_meta.ui.visibility`. FastMCP 3.4.4 keeps plain app-only tools in `tools/list` (MAP §4), so the host or `a2kay bridge` must filter them |

## 6. Trade-offs, and when to build transport 2

**Bought:**

- One gateway, one href codec, one client and one test across both surfaces. A view is about
  15 lines and touches one file.
- The interface is two methods wide, and everything behind it is deep.

**Paid:**

- **htmx is dropped.** Byte-identical fragments and htmx's attribute model conflict: `hx-*`
  does nothing inside the sandbox, and a `<script>` inserted via innerHTML does not run (MAP §5).
  We own about 80 lines of JS instead: history, focus, debounce, and later morph through a
  vendored idiomorph (3.8 kB). The repo has no JS test harness, so the client is tested only
  through the Python contract test and by hand. The fallback is contained: `load.http.js`
  could delegate to `htmx.ajax`, but then the browser would behave differently from the app.
- **Chrome composition diverges.** The browser composes the full page on the server (first
  paint, works without JS). The app fills the empty regions of the same `Layout.document`
  from the client. This is the one honest divergence. It is not covered by byte equality, only
  by sharing `Layout`.
- **Determinism (I5) constrains views.** No relative "edited 3 min ago" rendered on the server;
  the client formats from a `datetime` attribute.
- **Payloads are larger than JSON,** and fragments are useless to text-only hosts. That is fine
  for `ui_render` because it is app-only.
- **The MCP App gets less.** No live push. Claude discourages inline multi-view navigation, so
  the app is a fullscreen single app with internal routing (MAP §2). Sizing is up to the host.

**Rejected: the browser over `tools/call`.** The three reasons above: the header gate,
GET semantics and SSE. Sending the browser through the wire gateway adds a JSON unwrap and a
token proxy, and buys no consistency the in-process dispatcher does not already give.

**Building transport 2 early or late.**

- **Early, as code plus the contract test only:** about 100 LOC (`ui/app.py` about 40,
  `load.app.js` about 10, the test about 50). Shipping the app shell later adds the ext-apps
  `App` bundle inlined into `ui://` (`app-with-deps`, 98 KB gz, MAP §3), a pin to maintain across
  the 1.x→2.x churn; a hand-rolled postMessage JSON-RPC is the alternative.
  - It makes the server seam real on day one. With one adapter it would be hypothetical, and
    the interface would bend to htmx.
  - It keeps htmx-isms out of every fragment from the first view, instead of auditing every
    fragment later.
  - Risk: the host-side value is unproven. No Claude surface renders apps from a localhost HTTP
    server, and the stdio `a2kay bridge` route is unverified (MAP verdict, spike 1). Until
    then, adapter 2's only real caller is the test.
- **Late:** costs nothing now. But every view written against htmx alone accumulates
  transport coupling (`hx-target`, out-of-band swaps, inline scripts), and the retrofit becomes
  a rewrite of the client and an audit of every fragment.
- **Recommendation:**
  - Build adapter 2 and the contract test in v1.
  - **Gate shipping** on spike 1 (Claude Desktop + `a2kay bridge` renders a `ui://` resource).
    "Shipping" means three things: registering `ui://a2kay/app.html` in serve, the app shell,
    and attaching `_meta.ui.resourceUri` to `entity_read`/`search`.
  - That last step leaves the frozen twelve's names unchanged but changes their metadata, so
    it needs its own OpenSpec change.

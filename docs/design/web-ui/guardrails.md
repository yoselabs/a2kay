# Web UI guardrails — checks, not conventions

Design, 2026-10-04. Input: `docs/research/web-ui-stack.md`, `docs/research/mcp-apps-as-web-ui.md`.
Settled before this doc: server-rendered HTML, htmx, Tailwind standalone, verbs only under
principal `ui`, UI-only verbs on a hidden surface, `/ui` beside `/mcp` in a parent Starlette app,
no auth yet, MCP App reuse later. Every rule below is a check that `make check` runs. A rule
with no check is not in this doc.

Views: **htpy, not Jinja2** — mechanism 4 needs pyrefly to see view parameters; a Jinja context is `dict[str, Any]`.

## 0. Layout the checks assume

```
src/a2kay/ui/
  verbs.py     UiVerbs Protocol — the only verbs the UI can name
  urls.py      every /ui URL is built here and nowhere else
  views/       pure: wire model in, htpy Node out
  fields.py    FieldType -> Node, exhaustive
  markdown.py  body -> Node (any-markdown + a resolver callback)
  routes.py    Starlette handlers: request -> UiVerbs -> view
  events.py    the SSE stream
  mount.py     build_ui_app(c: Components) — the one composition point
  static/      app.css (generated, committed) · js/ (ours) · vendor/ + MANIFEST.toml
```

## 1. Import contracts (`[tool.importlinter]`)

Add `a2kay.ui` to the entrypoint tier of the existing `layers` contract (`... : a2kay.menubar : a2kay.ui`).
Then three `forbidden` contracts:

```toml
[[tool.importlinter.contracts]]
# The UI reaches the vault through verbs only. Components carries stores; only mount.py may hold it,
# and mount hands routes a UiVerbs, never Components.
name = "web ui reaches verbs only: no services, stores or core I/O"
type = "forbidden"
source_modules = ["a2kay.ui"]
forbidden_modules = [
    "a2kay.app", "a2kay.services", "a2kay.transport", "a2kay.bootstrap", "a2kay.mcp",
    "a2kay.core.files.frontmatter_io", "a2kay.core.files.document", "a2kay.core.files.file_pattern",
    "a2kay.core.vault.layout", "a2kay.core.vault.vault_paths", "a2kay.core.vault.config_home",
    "a2kay.core.vault.attachments", "a2kay.core.events", "a2kay.core.writes.write_guard",
    "a2kay.core.writes.leases", "a2kay.core.vault.owner_lock",
]
ignore_imports = [
    "a2kay.ui.mount -> a2kay.app",          # THE OWNER: builds UiVerbs from Components
    "a2kay.ui.mount -> a2kay.core.events",  # adapts ChangeEvent to a wire ChangeNotice
]

[[tool.importlinter.contracts]]
name = "ui views are pure: wire in, HTML out"
type = "forbidden"
source_modules = ["a2kay.ui.views", "a2kay.ui.fields", "a2kay.ui.markdown"]
forbidden_modules = ["a2kay.routers", "a2kay.ui.routes", "a2kay.ui.mount", "a2kay.ui.verbs", "a2kay.ui.events"]

[[tool.importlinter.contracts]]
# Same shape as "desktop shell stays optional". serve is the one importer, lazily, behind find_spec.
name = "web shell stays optional: nothing but serve imports the UI"
type = "forbidden"
source_modules = [
    "a2kay.core", "a2kay.wire", "a2kay.transport", "a2kay.services", "a2kay.routers",
    "a2kay.app", "a2kay.mcp", "a2kay.cli", "a2kay.owner", "a2kay.menubar", "a2kay.jobsdk",
    "a2kay.__main__",
]
forbidden_modules = ["a2kay.ui"]
```

External packages (starlette in views, `pathlib`/`os` in the UI) need `include_external_packages`,
which is global and changes every contract's graph. Use an AST test instead,
`tests/ui/test_ui_imports.py`: views import none of `starlette`, `fastmcp`, `duckdb`; no `a2kay.ui`
module imports `pathlib`, `os`, `shutil`, or calls `open(`.

`[web]` extra: `web = ["htpy>=26.5,<27", "mdit-py-plugins>=0.6,<1"]`, plus `[tool.deptry]` per-rule
ignores for these, as for `rumps`. Headless test, copied from `test_serve_spine_imports_without_the_desktop_shell`:

```python
def test_serve_runs_without_the_web_extra(tmp_path) -> None:
    code = (
        "import sys; sys.modules['htpy'] = None\n"          # import of htpy now raises
        "import a2kay.__main__, a2kay.serve\n"
        "assert not any(m.startswith('a2kay.ui') for m in sys.modules)\n"
        # then build serve's parent app over a tmp vault: no /ui mount, /mcp unchanged
    )
    subprocess.run([sys.executable, "-c", code], check=True)
```

## 2. Contract tests (`tests/ui/`)

**Totality over the ontology** — `test_views_total.py`. Parametrized over every type from
`ontology_router.list_types()` **plus** a generated type per seed (`range(20)`, seed in the test id).
The generator registers, through `ontology_router.register`, one field per shape `field_types`
defines: each `SCALAR_TOKENS` entry, `link[any]`, a list of links, `enum[a<b<c]`, an inline node
kind. It then creates four entities whose values are absent, empty, valid, and **malformed** (a
string in a date field, a link that resolves to nothing). Reads are total in this codebase
(`core/schema/coerce.py`), so a malformed value must render as a finding, not a 500. Every page and every
fragment route is fetched for every entity. Each response must pass `assert_page_invariants`.

`fields.py` matches over `FieldType` shapes and ends in `assert_never`. A new shape is a pyrefly
error before it is a missing renderer.

**`assert_page_invariants(html, *, tmp_path)`**, one function used by every UI test:

- strict parse (`html5lib.HTMLParser(strict=True)`) raises nothing
- `html[lang]`, non-empty `<title>`, one `<main>`, one `<h1>`; ids unique
- no text node outside `pre, code` contains `None`, `undefined`, `{{`, `[object`, `Traceback`
- no `<script>` without `src`; no `on*`, `hx-on*` or `style` attribute (behaviour lives in our ES
  modules, keyed on `data-*`, so it survives an MCP App sandbox)
- every `script[src]`, `link[href]` starts `/ui/static/` and names a file in the manifest or `static/js/`
- `img` has `alt`; `input, select, textarea` has a `label[for]` or `aria-label`; `button` has text or `aria-label`
- **no path leak**: `str(tmp_path)`, `str(Path.home())`, `file://` appear nowhere; no `href` ends `.md`
- no vault-relative `path` field rendered outside an element with `data-path` (the one place it is shown)

**Links resolve** — `test_crawl.py`. BFS from `/ui/` over the fixture vault with Starlette's
`TestClient`. Every `href`, `src`, `action`, `hx-get`, `hx-post`, `sse-connect` value starting with
`/ui` returns < 400, and every page reached passes the invariants. A wikilink that resolves to
nothing renders `<a data-broken>` with no `href`, so the crawl never needs an exception list.
An AST test backs it: no string literal starting `/ui` outside `urls.py`.

**XSS** — an entity titled `<script>x</script>` with a raw-HTML body. Markdown runs with
`{"html": False}`; the test asserts no `script` element reached the DOM. htpy escapes by default;
an AST test forbids `markupsafe.Markup(` outside `markdown.py`.

**Hidden surface** — `"ui"` joins `_SURFACES` in `routers/_base.py`. Tests:
- `test_mcp_surface_invariant.py` unchanged and green: the frozen twelve still hold. A UI verb added
  with default `surfaces=None` lands on MCP too, and this test fails. That is the point of the freeze.
- new: every verb whose `expose` is `("ui",)` is absent from `tools/list` of **both** built FastMCP
  servers (agent and internal `api`), checked on the live server objects, not on descriptors.
- new: every `UiVerbs` method names a descriptor with `"ui"` in `expose`, and its
  `inspect.signature` equals the router method's. The UI cannot call `admin` verbs or drift from them.

**Principal** — a request that writes through `/ui` leaves an audit row with `principal == "ui"`
and a change event with the same. Not `None` (research §1b).

## 3. Snapshots vs. structure, a11y, validity

- **Structural assertions, no snapshots.** `architecture-2026-09.md` lists golden testing under
  "Rejected outright", and an agent fleet re-blesses a failing snapshot instead of reading it.
  Query with **BeautifulSoup + soupsieve** (`soup.select(...)`): both already in `uv.lock` via
  convert-md; declare `beautifulsoup4` in the dev group. selectolax is faster but adds a C dep for
  no gain at this page count. Tests assert what the user needs (`main h1` is the title,
  `aside [data-rel=backlink] a` lists the backlinks), not the markup around it.
- **a11y:** the static checks in `assert_page_invariants` cover most of what axe finds on
  server-rendered pages (names, labels, alt, landmarks, lang). axe through Playwright costs a ~150 MB
  browser, a slow lane, and flaky CI on macOS. **Not in `make check` now.** Add it as `make ui-audit`
  (not a gate) when the editor lands, because then focus and dynamic state matter.
- **Validity:** html5lib strict parse in the invariants. htpy builds well-formed trees, so this
  mostly catches markdown output and the one `Markup` site. Nu validator needs Java; skip.

## 4. "Verbs only" by types

- `routes.py` handlers receive `UiVerbs` (a `Protocol` whose methods return `a2kay.wire` models),
  injected by `mount.py`. `Components` never enters `routes.py` (contract 1 forbids `a2kay.app`).
- Views take wire models and return `htpy.Node`. `test_view_signatures.py`: for every public
  function in `a2kay.ui.views`, `typing.get_type_hints` gives parameter types whose `__module__`
  is `a2kay.wire.*`, `a2kay.ui.*` view-models, or builtins. A `Router`, store or `Path`
  parameter fails.
- Wire models stay the codec (AGENTS.md §2). A view needing a different shape gets a
  view-model in `ui/` built from wire models, never a second read.

## 5. Assets

**Tailwind drift.** Pinned binary through `pytailwindcss` (dev group), `TAILWINDCSS_VERSION=v4.3.3`.
`@source` covers `src/a2kay/ui/**/*.py`.

```make
TW = TAILWINDCSS_VERSION=v4.3.3 uv run tailwindcss
CSS_IN  = src/a2kay/ui/static/app.in.css
CSS_OUT = src/a2kay/ui/static/app.css
css:
	$(TW) -i $(CSS_IN) -o $(CSS_OUT) --minify
css-check:
	@t=$$(mktemp); $(TW) -i $(CSS_IN) -o $$t --minify 2>/dev/null \
	 || { echo "css-check: tailwind unavailable -- CANNOT VERIFY, not a pass" >&2; exit 2; }; \
	 cmp -s $$t $(CSS_OUT) || { echo "app.css is stale: run make css" >&2; exit 1; }
check: guard preset lint typecheck archlint css-check spell deps test
```

Tailwind finds classes by scanning source text, so a class built at runtime
(`f"text-{color}-600"`) is silently missing from the CSS. AST test: every `class_=` argument and
every class string in `ui/` is a literal, or a literal picked by a `dict`/`match`.

**Vendored JS** — `static/vendor/MANIFEST.toml`, one entry per file:

```toml
[[file]]
path = "htmx.min.js"
upstream = "https://cdn.jsdelivr.net/npm/htmx.org@4.0.0/dist/htmx.min.js"
version = "4.0.0"
sha256 = "<hex>"
```

`test_vendor_manifest.py`: the set of files in `vendor/` equals the manifest's set; each sha256
matches; our own `static/js/*.js` contain no `eval(`, `new Function`, `innerHTML =`, or `import`
from `http`. The page invariants already tie every `<script src>` to this manifest.

**CSP.** `/ui` responses carry `Content-Security-Policy: default-src 'self'; script-src 'self';
style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`. A test asserts the
header on every crawled page. This is the browser-side check for the inline-script rule, and the
same policy an MCP App sandbox would impose.

## 6. SSE and shutdown

The trap, corrected from the research: uvicorn drains open connections **before** it runs lifespan
shutdown. So a shutdown event set in the lifespan teardown arrives after the drain it was meant to
end. async-scope's `_stop` docstring also records that `force_exit` alone does not return on
uvicorn 0.51 with a held response. Mechanism:

- `serve` drops bare `uvicorn.run` for a `uvicorn.Server` subclass whose `handle_exit` first sets
  `ui_state.closing` (an `asyncio.Event`), then calls super. It also sets `timeout_graceful_shutdown=3`.
- `events.py` streams from `closing.wait()` raced against the queue. It ends with `event: bye` on
  close. The subscription is `bus.subscribed(cb)` in a `with`, so the unsubscribe handle cannot be
  dropped (AGENTS.md §2, returned handle).

Tests (`@pytest.mark.net`):

```python
def test_serve_exits_with_an_open_event_stream(tmp_path) -> None:
    proc = start_serve_subprocess(tmp_path)              # real `python -m a2kay serve`
    with httpx.stream("GET", f"{proc.url}/ui/events", timeout=10) as r:
        next(r.iter_lines())                             # stream is live
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=5) == 0                 # not a hang, not a kill
    assert port_is_free(proc.port)

def test_a_closed_tab_unsubscribes(client, components) -> None:
    before = components.events.subscriber_count()        # new read-only accessor
    with client.stream("GET", "/ui/events") as r:
        next(r.iter_lines())
    assert components.events.subscriber_count() == before
```

Plus: a full queue (bounded, `maxsize=256`) emits `event: resync`, never silence.

## 7. Spec flow

New capabilities, each its own `openspec/specs/<name>/spec.md` through the normal change flow:

| capability | owns |
|---|---|
| `web-ui-shell` | parent app mount, `/mcp` URLs unchanged, static serving, CSP, `[web]` optional |
| `web-ui-views` | entity page, type index, backlinks/relations, totality over the ontology |
| `web-ui-markdown` | body rendering, wikilink resolution (render agrees with the index), raw HTML off |
| `web-ui-live` | SSE notices, resync on overflow, shutdown with open streams |
| `mcp-surface` (delta) | requirement "UI-only verbs are never on MCP or api" |

Mapping is checked. Each test carries `@pytest.mark.scenario("web-ui-views", "<Scenario title>")`.
Register `scenario` in `markers`. `tests/ui/test_spec_coverage.py` parses every
`#### Scenario:` under `openspec/specs/web-ui-*/spec.md` and fails on a scenario with no marked
test, or on a marker naming a scenario that does not exist. A deleted test or a renamed scenario
fails the gate.

## 8. Shelf candidates

| candidate | verdict | why |
|---|---|---|
| Markdown -> HTML with a link-resolver hook | **Evolve `any-markdown`**: `Markdown.to_html(resolve, *, html=False)` | DEEP: code-span exclusion must match `replace_wikilinks`, and the shelf piece already owns that. Shape-proven once `ui/markdown.py` ships. Not a new package. |
| SSE stream from a sync bus, with bounded shutdown | **Evolve `async-scope[asgi]`**: `event_stream(subscribe, *, closing, maxsize, heartbeat)` | It already owns "a response that never ends" (`_stop`, the sse-starlette reset). The shutdown ordering is a dependency sharp edge, trigger 2. Promote once §6 tests pass. |
| Token -> cookie bootstrap for loopback ASGI apps | **Defer** | No auth now. When it lands, promote it together with `ServerTokenMiddleware` as `loopback-gate`. No library is wrapped, so no `any-` prefix. |
| AppBridge host shell (JS) | **Skip** | Not STABLE: ext-apps went 1.x -> 2.x in Sept 2026, and in-Claude rendering is unverified. |
| Vendor-manifest + sha256 check | **Local test** | ~40 lines, not DEEP. |
| Tailwind pin + drift target | **Local Makefile** | Shallow; copy it if a second repo wants it. |
| htpy components (layout, sidebar, field cells) | **Product** | They are a2kay's UI, not substrate. |

## 9. How an agent fleet rots this UI, and the check that catches each

1. **Shortcut past the verbs.** A sidebar wants "recent entities"; an agent passes `Components` or
   a DuckDB query into a handler. Caught by: contract "web ui reaches verbs only", the AST
   `pathlib`/`open` test, and `test_view_signatures`.
2. **A new type or field shape renders `None` or 500s.** Packs add kinds, and hand-edited files
   hold malformed values. Caught by: seeded ontology totality, the malformed-value entities, and
   `assert_never` in `fields.py`.
3. **Dead links after a route rename.** URL strings get hand-written in views. Caught by: the
   crawler and the "no `/ui` literal outside `urls.py`" AST test.
4. **Inline JS, a CDN script, an `hx-on` shortcut.** It works in the browser and breaks the CSP
   and MCP App reuse. Caught by: the page invariants, the CSP header test, the vendor manifest.
5. **CSS drift.** A class is added in Python but `app.css` is not rebuilt, or the class is built at
   runtime. Caught by: `make css-check` and the literal-class AST test.

Also covered: a UI verb on MCP (surface freeze), SSE leak or hang (§6), path leak (invariants).

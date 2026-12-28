# Web UI — design C: the ontology drives the UI

One of three parallel designs ("design it twice"). Constraint taken: optimise for the most
common caller and make the default trivial. The common caller is **a type nobody wrote UI
for** — types are user data and `ontology.register` adds them to a live server. So a page,
a sidebar place, a search facet and (later) an edit form are *derived* from `EntityType`;
per-type code is an optional override, never required.

Settled inputs reused, not re-argued: Python renders HTML; `/ui` mounted beside `/mcp`; the
UI calls verbs only, under principal `ui`, through a hidden surface; htmx + Tailwind;
markdown via any-markdown `replace_wikilinks` pre-pass + markdown-it-py
(`docs/research/web-ui-stack.md`). Behaviour lives in `data-*` + vendored ES modules, never
`hx-on:`, so fragments survive an MCP App sandbox later.

## The two strata

The architecture review (`docs/design/architecture-2026-09.md`, design C) split the domain
into a **closed** stratum owned by code and an **open** one owned by the user. The UI uses
the same split:

- **Open — entity types.** Never matched by name anywhere in the default path. A page is a
  function of an `EntityType` value, not of a type name.
- **Closed — field kinds.** The field-type grammar (`core/schema/field_types.py`) is small and
  owned by a2kay: scalar × {string, int, bool, datetime, object}, `list[string|object]`,
  `link[...]`, `list[link[...]]`, `list[<inline kind>]`, `enum[a < b]`. Widgets key on this
  closed set, so they *can* be checked exhaustively.

All the leverage comes from that: about a dozen widgets cover every type that will ever be
registered.

## 1. Interface

Module `a2kay.ui` (new). Four public names; everything else is private.

```python
class WidgetKey(StrEnum):         # in core/schema/field_types.py, beside parse() — one file per grammar change
    TEXT, INT, BOOL, DATETIME, OBJECT, TEXT_LIST, OBJECT_LIST,
    LINK, LINK_LIST, INLINE_LIST, ENUM, UNPARSED

def widget_key(spec: FieldSpec) -> WidgetKey:
    """Total. `string` + `enum:` -> ENUM; a token parse() rejects -> UNPARSED (never raises)."""

class Widget(Protocol):
    def read(self, spec: FieldSpec, value: object, ctx: RenderCtx) -> Renderable: ...
    def edit(self, spec: FieldSpec, value: object, name: str) -> Renderable: ...   # later; slot exists now
    def parse(self, spec: FieldSpec, form: FormData, name: str) -> object: ...      # later

@dataclass(frozen=True)
class TypeView:                    # the optional per-type override; every knob defaults to "derive"
    header: tuple[str, ...] = ()           # fields shown as pills under the title
    hidden: tuple[str, ...] = ()           # fields never shown on the page
    groups: tuple[tuple[str, tuple[str, ...]], ...] = ()   # ("Evidence", ("evidence", "counter_evidence"))
    widgets: Mapping[str, Widget] = {}     # per-field widget swap
    title: Callable[[EntityRead], str] | None = None
    tree: TreeRule | None = None           # e.g. TreeRule.by_date("date") for journal
    sections: tuple[Section, ...] = ()     # extra sections appended after the derived ones

def layout_for(schema: EntityType, view: TypeView | None) -> Layout:
    """Pure, total. The derived 'UI schema' for one type: header, property slots in order,
    body mode, child sections, inbound sections, tree placement, plus `warnings`."""
```

Routes (thin, in `a2kay.ui.routes`): `GET /ui/e/{type}/{id}`, `/ui/tree/{uri}` (one level,
htmx lazy), `/ui/search?q=&type=`, `/ui/events` (SSE). Each does: verbs → `layout_for` →
render. `HX-Request` decides fragment vs full page; same component either way.

**What `layout_for` derives from `EntityType`** — the whole default UI:

| from the ontology | becomes |
|---|---|
| inherited `title` (or override `title`) | page title; falls back to `id`, never blank |
| `fields`, declaration order, own before `inherited` | property panel rows (`aliases`, `legal_name`, `extra` collapse into "More") |
| `FieldSpec.required`, `default` | required marker; a missing value shows the default, muted |
| nested `fields` / `item_key` (`list[object]`, `list[<inline>]`) | a sub-table; recursive over the sub-`FieldSpec`s, `item_key` titles each row |
| `body_policy` | `none` → no body; `derived` → body with a "derived from source" marker, read-only in edit |
| `children` (`composition()`) | one section per child type, cardinality badge (`0..n`), rows from `graph.contains(transitive=False)` |
| backlinks grouped by `(source type, edge_type)` | inbound sections: "claim · evidence (3)". `edge_type` **is** the link field name, so this is the exact inverse of other types' link fields; `mention` is its own section |
| `contained_in` chain | breadcrumb |
| `when_to_use`, `guidance` | the "?" help popover on the type badge |
| `placement` (`root_pattern` / no `{parent_path}`) and `valid_parents` | sidebar: root types are top-level groups; only `effective_shape() == "container"` expands; children by `composition()` |
| `list_types` | search facets: one checkbox per type → `search(kinds=[...])`, already supported |
| frontmatter keys not in `fields` | a "Not in schema" block, raw YAML. Reads are total; nothing is dropped |

**Invariants.**
- `layout_for` and every `Widget.read` are total: any `EntityType`, any frontmatter value →
  HTML. A value that does not fit its declared kind renders raw with a "mismatch" chip.
- No type name appears in `a2kay/ui` outside `views.py` (the override table). Enforced by a
  test that greps the package for the bootstrap type names.
- The ontology is read per request (`OntologyStore.schemas` is live), so a type registered
  a second ago has a page on the next request. No cache to invalidate.
- `set(WIDGETS) == set(WidgetKey)` — checked at import (see §5).
- A `TypeView` names only fields; `layout_for` reports any name the schema lacks in
  `Layout.warnings`, shown as a banner on that page. Types change live; an override must not
  crash a page because a field was renamed.

**Error modes** (each a rendered page, never a 500 from the read path):

| case | result |
|---|---|
| unknown type in URL | 404 page listing types (from `list_types`) |
| entity missing | 404 with "search for `<id>`" link |
| value ≠ declared kind (`"5m"` in an `int`) | raw value + mismatch chip |
| field token the grammar rejects | `UNPARSED` cell: "unsupported field type `<token>` on `<type>.<field>`" in red |
| unresolved link value | chip styled as broken, links to search, not to a 404 |
| override names a missing field | page renders; warning banner names the override and field |

## 2. Usage

**A new type with zero UI code.** An agent registers:

```yaml
name: recipe
file_pattern: Recipes/{id}-{slug}/README.md
shape: container
when_to_use: "A dish we cook."
fields:
  - {name: title,     type: string, required: true}
  - {name: cuisine,   type: string, enum: [italian, thai, other]}
  - {name: author,    type: "link[person]"}
  - {name: cooked_on, type: datetime}
  - {name: steps,     type: "list[string]"}
children: {journal: 0..n}
```

Next request: the sidebar shows a top-level **recipe** group (no `{parent_path}`, so root;
container, so expandable); the search box gains a **recipe** facet;
`/ui/e/recipe/1` shows the title, a property panel (`cuisine` as a chip, `author` as a
link chip to `person/…`, `cooked_on` as a date, `steps` as a list), the markdown body, a
"journal (0..n)" section, and — on Robin Vale's person page — a new inbound section
"recipe · author (1)". Later the edit form is the same `fields` through `Widget.edit`.

**An override for one type** (`a2kay/ui/views.py`, the only file allowed to name types):

```python
VIEWS: dict[str, TypeView] = {
    "claim": TypeView(
        header=("status",),
        groups=(("Evidence", ("evidence", "counter_evidence", "rejected_evidence", "refuted_by")),),
        widgets={"status": StatusPill(tone={"supported": "ok", "refuted": "bad"})},
    ),
    "journal": TypeView(title=lambda e: e.id, tree=TreeRule.by_date("date"), hidden=("date_precision",)),
}
```

Every knob is optional and additive. Deleting the `claim` entry gives back the default
page, not a broken one.

**Tests** (tests-first, `tmp_path` vault, `asyncio.run`, bs4 to assert):

```python
def test_every_grammar_shape_renders(tmp_path):
    # one field per grammar shape — the list is generated from field_types, not typed by hand
    vault = make_vault(tmp_path)
    asyncio.run(vault.ontology.register(definition=type_with_every_field_shape("gadget")))
    asyncio.run(vault.entity.create(type_="gadget", fields=sample_values("gadget"), body="# Acme"))
    page = bs4(render(vault, "gadget", "1"))
    for f in vault.schema("gadget").fields:
        cell = page.select_one(f'[data-field="{f.name}"]')
        assert cell is not None and cell.get_text(strip=True), f.name   # no silent blank
    assert page.select_one('[data-section="search-facet"] [value="gadget"]')

def test_bootstrap_types_have_no_layout_warnings():
    for schema in load_packs("kernel", "k"):
        assert layout_for(schema, VIEWS.get(schema.name)).warnings == ()
```

## 3. What is hidden

Behind `layout_for` + the widget table, a route author never sees: parsing type tokens;
which field is the title and the fallback chain; inherited base fields and where they go;
`body_policy` resolution; turning `[[person/12]]` into a URL and a chip (and its broken
state); grouping backlinks into inverse-relation sections; deriving tree roots from
placement and composition; cardinality display; empty states; the `version` token carried in
a hidden input for later edits; which verbs to call in which order for one page (`entity.read`,
`graph.contains`, `graph.backlinks`, `graph.contained_in`, `ontology.describe`).

Depth check: the interface is ~four names; the implementation is the whole page grammar.
Deletion test: remove `layout_for` and every route re-derives sections from `EntityType` by
hand, differently.

## 4. Adapters

**Port `UiReads`** (the hidden `ui` surface): `entity_read`, `type_schema` (returns
`EntityType`, not `TypeDescription` — `_describe` drops nested `fields`, `one_of`,
`inherited`, which the widgets need), `contains`, `contained_in`, `backlinks`, `list_types`,
`search`. Today these are split across `_CLI` (`describe`, `contains`, `contained_in`) and
`_SPOKE` (`backlinks`); they gain a `ui` surface, invisible on `/mcp`.

- **In-process adapter** (production): calls routers directly inside a `call_context`
  with principal `ui`, so `@audited` rows and change events are attributed.
- **Fake adapter** (tests): dict-backed, for widget/layout tests that need no vault.
- **MCP App adapter** (later): the same `render()` output returned from an app-only tool
  (`visibility: ["app"]`); the shell forwards `tools/call`. Same HTML, different transport.

Two adapters exist from day one (in-process, fake), so the seam is real. On the output side,
`page` vs `fragment` is one flag on the same component, not a second adapter.

Live updates: the SSE bridge maps a `ChangeEventBus` event for the open URI to "refetch this
page"; an event whose path is an ontology `.yml` maps to "refetch sidebar + facets". If type-definition
writes do not publish on the bus today, that is the one gap to close (a `type` event) — the
UI itself needs no change, because it re-reads the ontology per request.

## 5. A missing widget fails loudly

A missing widget means a new **field kind** (types never need widgets). Three layers:

1. **Import/startup.** `WIDGETS: dict[WidgetKey, Widget]` is checked when `a2kay.ui` is
   imported: `missing = set(WidgetKey) - WIDGETS.keys(); if missing: raise MissingWidget(missing)`.
   `serve` does not start with a hole in the table. `WidgetKey` lives in `field_types.py`
   beside `parse`, so whoever adds a grammar shape edits the enum in the same file.
2. **Test gate.** `FieldType` is "exactly one shape set" — a product, not a sum pyrefly can
   check. So a test enumerates the grammar (every `SCALAR_TOKENS` member, its `list[]`, a
   link, a link union, `link[any]`, a list of links, an inline kind, an enum) and asserts
   `widget_key` returns a non-`UNPARSED` key for each, then renders each through the table.
   A new `parse` branch without a `widget_key` branch fails here. Plus a grep-test: every
   regex/branch in `parse` has a sample token in that list.
3. **Render.** A token that reaches a page anyway (an old vault's hand-edited `.yml`) hits
   the `UNPARSED` widget: a red cell naming type, field and token, and the raw value below.
   The page still renders — reads are total — but the hole is visible, never a blank `<dd>`.
   The same token already surfaces in `validate_vault` via `type_token_error`.

## 6. Trade-offs

- **Uniform, not beautiful.** Every unoverridden page is a Notion-database row with a body.
  Body-first types (journal, artifact) look generic until someone adds a `TypeView`. That is
  the price of zero-code defaults; the override is cheap, and only for the types that earn it.
- **The grammar is thin on meaning.** `url`, `email`, dates kept as `string` render as text.
  The `TEXT` widget may auto-link `http(s)://` values — the one value-sniff allowed. Better
  meaning needs grammar tokens (`url`, `date`), which then need widgets — and §5 forces that.
- **Overrides in Python, not in the ontology.** v1 keeps `TypeView` in code (typed, tested).
  If the same knobs recur (header fields, groups, icon, plural label), promote them to an
  optional `display:` block in the type's `.yml` — then a registering agent sets them with
  no code at all. Rule of three before adding a key to the ontology file format.
- **Edit forms inherit unsolved rules.** `conditions` (required while another field has a
  value) and `one_of` need `Condition.holds` evaluated per keystroke or per submit; this
  design reserves `Widget.edit`/`parse` and leaves the editor itself to its own design.
  Inline-list editing (`list[employment]`) is the hardest widget and should come last.
- **Wider hidden surface.** Five more verbs gain the `ui` surface, and `type_schema` exposes
  the full `EntityType` — a second reader of the ontology model besides `_describe`. Pinned
  by a contract test on the `ui` surface, separate from the frozen `/mcp` one.
- **Per-request ontology read** costs a dict lookup and a pure function; caching would add
  an invalidation path for no measured gain.
- **Heuristics are still guesses**: title fallback, "own fields before inherited", which
  backlink groups to show first. They are one function each and overridable, but a wrong
  default shows on every type at once — the flip side of the leverage.

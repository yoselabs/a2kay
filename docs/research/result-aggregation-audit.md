# Result aggregation audit (2026-10-06)

Trigger: bead `a2kay-ge5f`. `find(text=<question>, limit=3)` returned 3 `related` rows, `total: 0`
and a `next_cursor`. An agent read that as "nothing found".

Question: is this one bug, or a class the code structure allows?

**Verdict: a class.** 11 confirmed instances across `find`, `read`, `intro` and two spoke verbs,
each reproduced by a failing test. The class has two shapes. In the first, an aggregate is
computed from a different collection, or from the same collection at a different moment, than
the rows it describes. In the second, a filter runs after a cap or slice, or is left out of the
count. The code already holds the pattern that prevents both: `graph_store._Filter`, described
as "shared by a page and its count, so the two cannot disagree". The structured `find` path uses
it. The text path, the read link counts and the intro stats bypass it.

Repro file: `/private/tmp/claude-501/-Users-example-user-Workspaces-a2kay/31da5703-38f1-47e1-bc1b-9a85c8411b71/scratchpad/aggregation/test_repro.py`
(scratch; Appendix A has enough to rebuild it). Run:

```bash
PYTHONPATH=. UV_PYTHON=3.12 uv run pytest -p tests.conftest --rootdir=. -o addopts="" -s -q <path>/test_repro.py
```

`-p tests.conftest` loads the suite's reranker stub. Result: 11 failed (R1–R10, R1b). The R10
control passes.

---

## 1. Inventory: every aggregate beside its rows

Status: **C** = confirmed by a failing repro; **S** = suspected, not reproduced; **OK** = derived
from the same object as its rows.
Spec: **pinned** = a spec scenario asserts the current behaviour; **violates** = breaks a SHALL;
**silent** = no spec covers it.

### 1a. `find` with `text` — `services/retrieval.py` `_text_page` (l.208–260)

The rows and the fields come from several collections, built at different moments:

| Field | Computed from | When |
|---|---|---|
| `total` (l.241) | `matched = list(evidence)`, a snapshot | before `_fill_related` |
| `facets` (l.242) | `scope.within(matched)` | before the fill |
| `items` / window (l.253–257) | `keys = list(evidence)` | after `_fill_related` has mutated `evidence` in place (l.331) |
| `next_cursor` (l.255) | `len(keys) > offset + limit` | after the fill |
| fill decision (l.237–239) | `len(evidence) < offset + limit` | depends on the **cursor offset** |
| `withheld` (l.259) | `withheld - set(evidence)` | after the fill |
| ordered branch `total` (l.244) | `query_page`'s count is discarded (`_count`); `len(matched)` is used | — |

| # | Break | Invariant | St | Spec |
|---|---|---|---|---|
| R1 | `limit=1`, no exact match → `total=0`, 1 related row, `next_cursor` set | `offset+len(items) <= total`; cursor ⇒ more than `total` | C | pinned (vault-search l.161 "total is zero"; `test_other_phrasings_widen_only_the_related_tier` asserts `total == 0`) |
| R1b | Same query with `facet="type"` → `facets.values=[]` beside 3 rows | facets describe the rows' set | C | pinned (graph-index l.885 "counted set SHALL be the name and text rows") |
| R2 | 3 exact + 2 one-word matches. `limit=2` pages through 5 rows (3 text, 2 related); `limit=3` returns 3 rows and no cursor. The result set depends on `limit`, and on page 2 `total=3` while `offset+len(items)=4` | the set a query pages through does not depend on `limit` or the offset | C | silent |
| R9 | Page 1 (limit 2) → `capture/1,2`. Create an entity whose title is the text. Page 2 → `capture/2,3`: `capture/2` shown twice | each entity appears once across pages | C | **violates** graph-index l.743 ("page by keyset … each entity appears once across pages"); the text cursor is an offset into a list rebuilt on every call |
| R10 | 21 captures titled "Zephyrine a…" + 1 person "Zephyrine Zz". `find(text="Zephyr", type="person")` → `total=0`, no rows (control without the captures finds it) | count and rows cover the whole filtered set | C | **violates** vault-search "No per-leg candidate cap SHALL bound the text tier" in spirit: `nodes_prefixed(limit=20)` (graph_store l.1065) cuts before `allowed` and before the visibility cut |
| — | Rerank runs again on every page; a nondeterministic or model-warming rerank (`fuzzy.rerank` warming branch) reorders the related tail between pages | same as R9 | S | — |
| — | Ordered branch discards `query_page`'s `total` and uses `len(matched)`. Equal today; the second count would diverge if `within` and `allowed` ever disagree | AGENTS.md §2 "a returned handle is part of the contract" | S | — |

### 1b. `find` without `text` — `retrieval.page` l.195–206

| Field | Source | St |
|---|---|---|
| `items`, `next_cursor`, `total` | one `_Filter` → `query_page` (count + keyset window) | OK |
| `facets` | same `_Filter` → `graph.facet` | OK, except R3 |
| `withheld` | `match_uris(PRIVATE)` minus `total`: same filter, a second statement | OK; S under a concurrent write (two reads, no transaction) |

| # | Break | Invariant | St | Spec |
|---|---|---|---|---|
| R3 | 22 captures with distinct `subtype`, `facet="subtype"` → 20 values summing to 20, `total=22`, no truncation marker | for a single-valued field, `Σcounts == total` or the cut is marked | C | silent: spec says "up to 20" and gives no signal when it cuts. A list field's sum may exceed `total` by design; say so in the tool text |

### 1c. `read` — `services/entity_view.py`

| Field | Source | St |
|---|---|---|
| `links` + `link_counts` (l.130–160) | one loop over `link_ends`: rows and counts together, with a marker when cut | OK as a pattern |
| `link_counts["in:*:contained_in"]` | `link_ends(uri)`, which returns every end at **every** level (graph_store l.1079); `children += 1` with no visibility test | **R7** |
| `RefTitle.children`, `LinkRow.children`, `EntityRow.children` | `child_counts(..., visibility)`, filtered in SQL | OK |

| # | Break | St | Spec |
|---|---|---|---|
| R7 | Normal parent, restricted child. MCP caller: `read.link_counts` says `in:decision:contained_in: 2` (3 children counted in all); `find(parent, transitive=False).total == 2`; `row.children == 2`; `withheld` absent | C | **violates** entity-sensitivity D7 ("restricted is never counted"). A count leak as well as an inconsistency |

### 1d. `intro` — `services/discovery.py`

Three enumerations of the same nodes, each with its own filter:

| Section | Filter |
|---|---|
| `map.kinds[].count` (l.203–206) | `all_nodes(vis)`, `derived_from is None`, registered kinds |
| `ontology[].count/items` (l.417–428) | `all_nodes(vis)`, all nodes (inline items under `items`) |
| `stats.nodes_total` (l.460) | `all_nodes(FULL)` that `vis` admits, inline items included |
| `stats.sensitive` (l.455–458) | `all_nodes(FULL)`, `derived_from is None` |
| `stats.broken_refs` (l.461) | `graph.broken_refs()`, **no visibility** |

| # | Break | St | Spec |
|---|---|---|---|
| R6 | Private person with one inline employment. FULL: `nodes_total=3`. MCP: `nodes_total=1`, `sensitive={private: 1}`. 1+1 ≠ 3: the withheld inline item is in neither number | C | silent; contradicts the field's own docstring ("left out of every other number here") |
| R8 | A restricted note with a broken link. MCP: `intro.stats.broken_refs == 1`, `graph.broken_refs()` lists 0 | C | **violates** D7. Pinned by `tests/routers/discovery/test_meta_router.py:123` and `tests/services/discovery/test_discovery_service.py:151` (`== len(graph.broken_refs())`, unfiltered) |
| — | `asks.total/shown`: one list, OK. The `TypeLine` comment "the menu and the counts are one enumeration" holds inside the section and fails across sections | — | — |

### 1e. Spoke and CLI surface

| # | Verb | Break | St |
|---|---|---|---|
| R4 | `graph.edges` (retrieval l.465–482) | The cursor comes from the pre-filter window; items are filtered after. Pages `[0 items + cursor, 1, 1, 0 items + cursor, 0]` | C. The docstring calls it intended ("the cursor still moves past it"). Same shape as R10 |
| R5 | `search` (`search/query.py` l.143–156, `Retrieval.hits` l.569–587) | `total = len(named) + len(text)` counts keys before `_hit` can return `None` and before `hits()` drops non-entity files. A loose `.md` file: `total=2`, 1 hit | C |
| — | `profile_suggestion` | `backlinks_total=len(edges)` counts edges (two spellings of a link = 2); `identity_backlinks` drops nodes that are gone | S, CLI-only |

### 1f. Compliant shapes to copy

- `_Filter.compile` → `query_page` count + window + `facet` + `match_uris`: one filter value.
- `link_rows`: rows and counts in one loop, `link_counts` only when something was cut. Its
  weakness is upstream (R7): the input was not filtered.
- `sections.View` → `body`, `outline`, `truncated` from one object.
- `validate_vault.summary`: counted from the same `finding_rows` it returns.

---

## 2. The class, named

**Fields of one response derived from different sources** (page-envelope incoherence). Two
mechanisms:

1. **Temporal coupling through a mutable accumulator** (R1, R1b, R2, R9). `_text_page` passes
   `evidence: dict` into `_fill_related`, which fills it in place. Fields read before the call
   see one set; fields read after see another. Nothing in the types says which moment a field
   belongs to. `matched = list(evidence)` exists only to freeze "before". The fill decision also
   depends on the request's offset, so the set itself changes from page to page. The cursor is
   an offset into a list rebuilt on every call, so a write between calls shifts it. The
   structured path avoided this with a keyset (the `query_nodes` docstring states why); the text
   path has no stable sort key, so it fell back to an offset.
2. **Count and rows from separate queries with separate filters** (R3, R4, R5, R6, R7, R8, R10).
   The aggregate is a second query, or a pass over a different enumeration. Each copy carries
   its own idea of "what counts": visibility, derived nodes, caps, non-entity keys. Each new
   filter has to be added to every copy, and nothing fails when one is missed. In R4 and R10 the
   cap or slice runs before the filter.

What lets it happen:

- No type for "the result". Retrieval returns `FindPage`, a wire projection, assembled from
  locals in each branch (three branches build one `FindPage`). There is no immutable "all
  matches, each with its tier" value for every field to be derived from.
- `_Filter` covers SQL only. Once a step runs in Python (text tiers, fill, `link_ends`,
  `all_nodes` loops), the "page and count share one filter" guarantee is gone.
- Visibility is a parameter, not a property of the source. `link_ends` and `broken_refs()` take
  no visibility, or ignore it for counting, so a caller has to remember to filter.
- The tests check rows (refs, order, match labels). No test asserts a relation between the
  envelope fields, and two tests assert the inconsistent value as correct.

---

## 3. Structural fix: one result, one projection

Rule: **every aggregate on a response is a function of the same immutable value the rows are
cut from, and every filter (visibility included) is applied before any cap or count.**

### 3a. Text `find`

```python
Tier = Literal["name", "text", "related"]

@dataclass(frozen=True)
class Match:            # replaces _Evidence; carries its uri
    uri: str
    tier: Tier
    cids: tuple[int, ...] = ()
    hits: int | None = None

@dataclass(frozen=True)
class Ranked:
    matches: tuple[Match, ...]   # ranked, one per entity, exact tiers first; filtered, admitted only
    withheld: int                # private exact matches cut (D7, D8)
    def count(self, *tiers: Tier) -> int: ...
    def uris(self, *tiers: Tier) -> tuple[str, ...]: ...

def exact_tiers(text, scope, vector) -> Ranked          # pure: returns, never mutates
def with_related(base: Ranked, related: Sequence[Match]) -> Ranked   # new value, base untouched

@dataclass(frozen=True)
class Window:
    uris: tuple[str, ...]
    next_cursor: str | None
    total: int        # name + text
    related: int      # related rows in this result

def window(r: Ranked, *, offset: int, limit: int, print_: str) -> Window   # the only place items/total/cursor are computed
```

- `_text_page` becomes: `base = exact_tiers(...)` → `ranked = with_related(base, ...)` if the
  fill applies → `w = window(ranked, ...)` → facets over `ranked.uris("name", "text")` → rows.
  Every envelope field reads `ranked` or `w`.
- **Fill decision**: made on page 1 (offset 0) only, from `base` and `limit`, and written into
  the cursor (`{offset, filled}`); later pages obey it. This fixes R2. Same `limit`, same set.
- **`total` semantics**: keep `total` = name + text (spec, and meaningful). Add `related: int`
  (absent when 0). The related count is pool-bounded (`_RELATED_POOL`), so it is not a
  population size. Report it as "how many similar rows follow", never fold it into `total`.
  Invariants: `offset + len(items) <= total + related`; `next_cursor` present iff
  `offset + len(items) < total + related`.
- **Tool text** (router docstring): "`total` counts entities that match the words; `related`
  counts similar entities listed after them (at most 50). `total` 0 with related rows means no
  entity contains the words." This is the line an agent misread in `a2kay-ge5f`.
- **R9 (paging a ranking)**: ranked output has no stable keyset. The owner picks one:
  - (i) Cursor carries `{offset, filled}` plus a short hash of the uris already shown. A
    changed prefix is refused (`cursor_stale`) and the agent re-asks. Cheap and loud, but it
    re-asks.
  - (ii) Exact tiers page by keyset on `(tier, -score, uri)`, which is stable across unrelated
    writes. The related tail is not paged: one page, `related` tells how many. Matches the
    spec's keyset rule for the part that has a population.
  - (iii) Amend graph-index l.743 to exempt text pages (an offset, best effort). The cheapest,
    and it keeps the defect.

  Recommendation: (ii). The related tail is a suggestion list, not a population to walk.
- **R10**: remove the `limit=20` on `nodes_prefixed`, or pass `allowed`/`type_` into the SQL so
  the cap applies after the filter.

### 3b. Facets (R3)

`Facets` gains `truncated: bool` (or an `other: int` bucket). Computed in the same
`graph.facet` query (`LIMIT 21`, then cut to 20).

### 3c. Filtered sources (R4, R6, R7, R8, R5)

The filter moves into the source, so a count cannot see more than the rows:

- `link_ends(uri, visibility)`: return withheld ends as stubs for rows, as now, but count a
  child into `link_counts` only if `visibility.admits(level)`. Better, count children with
  `child_counts(…, visibility)` so `read` and `find` share one function (R7).
- `intro.stats.broken_refs`: use `Retrieval.broken_refs(visibility=…)`, the listing's own
  function, and count its rows (R8). Update the two pinning tests.
- `stats_section`: one enumeration and one predicate for `nodes_total` and `sensitive` (both
  include or both exclude `derived_from`) (R6).
- `edges`: filter in SQL (join `node` levels) before `LIMIT`, so the cursor comes from filtered
  rows (R4). Or keep it and document the invariant as "cursor may precede empty pages".
- `search()`: count `total` after the `owners`/entity filter, the way `_exact` does (R5).

### 3d. Size

| Part | Lines (approx.) |
|---|---|
| `retrieval.py` text path: `Ranked`/`Match`/`window`, `_exact`/`_fill_related` return values | ~150 rewritten, net ~+40 |
| Cursor payload `{offset, filled}` (or keyset for option ii) | ~30 |
| `FindPage.related`, `Facets.truncated`, router docstring | ~15 |
| `entity_view.link_rows`, `discovery.stats_section`, `search/query.search`, `edges` | ~30 |
| Spec deltas: vault-search (related count, fill rule, paging), graph-index (facet truncation, l.743), entity-sensitivity (counts) | 3 specs |
| Tests that flip: `test_find_fuzzy_tier` (×2 `total` asserts, stay valid + new `related`), `test_meta_router.py:123`, `test_discovery_service.py:151` | ~6 |
| New invariant module (§4) | ~150 |

About 400–500 lines across two OpenSpec changes. Split it: the **privacy counts (R7, R8, R6)**
are small, independent, and outrank the rest. Ship them first. Then **find-result coherence**
(R1, R1b, R2, R3, R9, R10, R5).

---

## 4. Invariant tests that catch the class

`hypothesis` is not a dependency (pyproject has none). Use table-driven tests over fixture
vaults; adding hypothesis later turns the same assertions into properties.

One assertion helper, `tests/_helpers.py`:

```python
def assert_page_invariants(page, *, offset: int, limit: int, single_valued_facet: bool = False) -> None:
    n = len(page.items)
    assert n <= limit
    reach = page.total + (page.related or 0)
    assert offset + n <= reach
    assert (page.next_cursor is not None) == (offset + n < reach)
    assert len({r.ref for r in page.items}) == n                       # one row per entity
    if page.facets:
        assert all(v.count <= page.total for v in page.facets.values)
        if single_valued_facet and not page.facets.truncated:
            assert sum(v.count for v in page.facets.values) == page.total
```

Plus `walk_pages(call, limit)`: follows the cursor to the end and asserts no ref repeats, the
union is independent of `limit` (2, 3, 20), and each page passes `assert_page_invariants`.

Where it runs:

| Where | What |
|---|---|
| `tests/contracts/test_questions.py` | after every question (cold vault), call `assert_page_invariants` when the answer is a `find` page. Today a text question never checks `total`; only one structured question (`total_of`, questions.yml l.99) does |
| `tests/services/search/test_find_fuzzy_tier.py` | `walk_pages` over the related-tier fixtures at `limit ∈ {1, 2, 3, 20}` (catches R1, R2) |
| new `tests/services/validation/test_result_invariants.py` | a parametrized matrix over one fixture vault: {text name-only, text-only, related-only, mixed} × {no filter, `type`, `parent`} × {unordered, `order`} × {no facet, column facet, list facet, >20 values} × {CLI, MCP principal}. Plus a "write between pages" case (R9) and a prefix-crowding case (R10) |
| same module, `read` | for each entity under the MCP principal: `Σ link_counts["in:*:contained_in"] == find(parent=ref, transitive=False).total == row.children`; if `link_counts` is absent, `len(links) <= 20` and no children; every count ≥ the rows shown for its key |
| same module, `intro` | `nodes_total(FULL) == nodes_total(MCP) + Σ sensitive` (same unit); `stats.broken_refs == len(graph_router.broken_refs())` under the same principal; `map.kinds[k].count == find(type=k).total` |
| `tests/sensitivity/` rig | reuse it: the canary vault already has private and restricted containers, children and links, so the MCP-principal half of the matrix comes cheaply |

The matrix asserts relations, not values, so it needs no expected answers and covers new tiers
and fields automatically. Each new envelope field joins `assert_page_invariants` with its
relation.

---

## 5. Would the benchmark or eval have caught it?

No. Both grade ranking, not the response an agent reads.

- `src/evals/retrieval/runner.py` (then `tests/retrieval_eval/`; l.180–215): one `find(text=…)` per query; reads only
  `page.items` order → nDCG@10, recall@20, MRR. It never reads `total`, `next_cursor` or
  `facets`, and never follows a cursor. R1 scores well there: the related rows are often the
  right answers.
- Cold-vault contract layer (`tests/contracts/test_questions.py`): refs, size, canaries. `total`
  is checked once, on a structured query (`total_of`). No text question asserts the envelope,
  and no case pages.
- The unit tests assert the inconsistent value as correct (`total == 0` beside related rows).

This is escape classes 2 and 7 of `docs/research/mcp-feedback/12-why-we-missed-it.md`.
Class 2, acceptance = conformance: the spec scenario says "total is zero", so a test pins it,
though no scenario asks what an agent concludes from `total: 0` next to three rows. Class 7,
rules in prose: "the two cannot disagree" lives in a `_Filter` docstring, not in a check, so the
code that bypassed `_Filter` broke the rule without failing anything. Class 1 (the consumer
side) is why no one asked whether `total` and `next_cursor` agree. The fix for the process gap
is §4's relation tests, run against the cold vault as part of the contract layer.

---

## Appendix A. Repro recipes

All use `init_and_build("kay-demo", …, pack="k")` (or `tests/sensitivity/_rig.build`), with the
suite's reranker stub loaded. The MCP principal is `with entered(Call(principal="mcp:test"))`.

| # | Setup | Call | Observed |
|---|---|---|---|
| R1 | 3 captures, body "The connection pool holds twenty." | `query(text="zzqx pool", limit=1)` | `total=0`, 1 `related` row, cursor set |
| R1b | same | `query(text="zzqx pool", facet="type")` | 3 rows, `facets.values=[]` |
| R2 | 3 captures with "connection pool", 2 with only "pool" | walk `query(text="connection pool")` at limit 2, then 3 | limit 2: 3 text + 2 related; limit 3: 3 text, no cursor |
| R3 | 22 captures, `subtype=st01..st22` | `query(type_="capture", facet="subtype", limit=1)` | `total=22`, 20 values summing to 20 |
| R4 | sensitivity rig | `retrieval.edges(edge_type="mention", limit=1, visibility=NORMAL)`, walked | pages `[(0,T),(1,T),(1,T),(0,T),(0,F)]` |
| R5 | capture "Quokka" body "The quokka census." + `loose-note.md` "Another quokka census." | `search_router.search(query="quokka census")` | `total=2`, 1 hit |
| R6 | company + private person with 1 employment item | `meta_router.intro(sections=["stats"])` as CLI and as MCP | FULL 3; MCP 1 + `sensitive.private` 1 |
| R7 | rig + restricted decision under `normal` | MCP: `read(normal)`, `query(parent=normal, transitive=False)`, `query(type_="project")` | link_counts children 3; total 2; row.children 2 |
| R8 | rig + restricted note with `[[Nowhere Inc]]` | MCP: `intro(stats)`, `graph_router.broken_refs()` | 1 vs 0 |
| R9 | 3 captures with "connection pool" | page 1 limit 2; create capture titled "connection pool"; page 2 with cursor | `capture/2` on both pages |
| R10 | 21 captures "Zephyrine aNN" + person "Zephyrine Zz" | `query(text="Zephyr", type_="person")` | `total=0`, no rows; control without the captures finds the person |

## 0. Precondition

- [ ] 0.1 `entity-is-fields-and-meta` is archived (fields are a typed mapping; only `services/files` knows frontmatter); verify with `openspec list` and `git log`

## 1. The Link value and its codec (tests first)

- [ ] 1.1 Tests: parse every stored spelling (D8) — `[[company/85|Acme]]`, `[[company/085]]`, `[[Acme]]`, `[[Acme|Acme Co]]`, bare `Acme` / `company/85`, unquoted YAML `[[Robin Vale]]` (list-in-list), scalar and list fields — into `Link` plus origin (`wikilink` / `frontmatter_ref`); fail first
- [ ] 1.2 Tests: render bound → `[[type/id|Title]]` (canonical id, `|[]` stripped from display, no title → `[[type/id]]`), waiting → `[[text]]`; render∘parse is stable
- [ ] 1.3 Implement `Link(ref, text)` and the parse/render functions in `core`; the file store parses link fields (top level and inline items) on read and renders them on write; 1.1–1.2 green

## 2. Write-time resolution (tests first)

- [ ] 2.1 Tests (id-links "resolves when it is written"): unique name binds; two Acmes → `ambiguous_ref` with `{ref, title}` candidates and file untouched; no match → waiting; `type/id` binds across a namesake of another kind; `R&D/Ops` is a name; `[[…]]` and `{ref, title}` inputs accepted; read→update round-trip is `changed: false`
- [ ] 2.2 Tests (validation "A link points at a kind"): name matching only a call and an anchor at `person/12` in `link[company]` → `link_target`; missing target allowed
- [ ] 2.2a Tests (id-links "anchored only when a2kay writes its entity"): update of a person holding `[[Acme]]` with one Acme saves `[[company/85|Acme]]`; a hand edit indexed by the watcher is not rewritten; a stored ambiguous `[[Acme]]` not sent in the write stays as written and does not refuse it
- [ ] 2.3 Implement resolution in the entity write path before `validate_entity`, scoped by the field's accepted kinds via `GraphStore.resolve(kinds=...)`; inline items included; values already in the file are resolved too and anchored when unique, left as written otherwise (design D7a); `ambiguous_ref` raised for the caller's own input only as the current validation error with `details.reason="ambiguous_ref"`; 2.1–2.2a green

## 3. Validation and indexer consume Link (tests first)

- [ ] 3.1 Tests: `link_format` accepts bare names and `type/id`, refuses empty, unbalanced `[[`, empty mapping; `validate_vault` checks explicit anchors' kind on files
- [ ] 3.2 Replace `validation._link_values` / `_check_links` string handling with `Link` values; delete the "write [[…]]" hint; 3.1 green
- [ ] 3.3 Tests (graph-index "Link fields become edges"): anchored and name-only spellings keyed `company/85` / `Acme`; old bare value → `frontmatter_ref`; waiting evidence binds later; `tests/services/test_edge_lifecycle.py` still green unchanged
- [ ] 3.4 Emit link-field edges from `Link` in `graph_inline_index` / `graph_indexer`; remove `wikilink_anchor` use for fields (body scan keeps it); 3.3 green

## 4. Read shape (tests first)

- [ ] 4.1 Tests (entity-crud "reads as ref and title"): bound reads current node title; waiting reads `ref: null`; deleted target reads `ref: null` with stored text; inline item evidence reads the same; loopback ctx and spoke rehydrate the same shape (`tests/services/jobs/test_loopback_ctx.py`)
- [ ] 4.2 Implement: read maps each link value to `{ref, title}` from the entity's edges (`source, field, key` → target) and target node; bundled jobs that read link fields updated; 4.1 green

## 5. Body mentions and resync (tests first)

- [ ] 5.1 Tests (entity-crud "unresolved body mentions"): nothing-match reported with empty candidates; ambiguous lists candidates; resolved not listed; code-span mentions not listed; never refuses
- [ ] 5.2 Add `unresolved_mentions` to `CreateResult` / `WriteResult`, filled from the entity's waiting body edges after the write indexes; 5.1 green
- [ ] 5.3 Tests (id-links "Display-name resync scan"): field link and inline-item link retitled; waiting links untouched; a bound name-only `[[Acme]]` not anchored; second run updates zero
- [ ] 5.4 Extend `services/link_names.py` to fields and inline items, writing through the store; 5.3 green

## 6. Docs and gate

- [ ] 6.1 Glossary: `Link`, waiting link, anchored link; intro/constitution text teaches `type/id` or a name for link fields and `[[…]]` for body mentions (grep packs for "write [[" guidance)
- [ ] 6.2 `openspec validate links-as-values --strict` passes
- [ ] 6.3 `make check` green across the whole codebase

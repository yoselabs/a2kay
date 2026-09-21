## 1. The module

- [x] 1.1 `services/retrieval.py` — holds the graph and search stores, and no vault root
- [x] 1.2 `page()` owns cursor encoding; `ref_to_uri` moves out of the router
- [x] 1.3 `broken_refs()` + `suggest()` — the only home for fuzzy matching
- [x] 1.4 `search()` reaches `IndexSet` for a cold build, removing the third entry point
- [x] 1.5 `GraphStore.query_nodes` gains `order_by` (`uri` | `path`)

## 2. The verbs

- [x] 2.1 `entity.list_` reimplemented over `Retrieval`, opening no file
- [x] 2.2 `graph.query` and `graph.broken_refs` delegate
- [x] 2.3 `search.search` delegates
- [x] 2.4 One `Retrieval` composed in `build_components`, shared by three routers

## 3. Prove it

- [x] 3.1 Differential test: both verbs return the same rows
- [x] 3.2 Test: the padded-folder id — the behaviour change, recorded
- [x] 3.3 Test: path-ordered paging, cursor resumes without repeat or gap
- [x] 3.4 Test: an unregistered type is an error, not an empty page
- [x] 3.5 `frontmatter_io` allowlist loses `a2kay.routers.entity`
- [x] 3.6 `openspec validate retrieval --strict`
- [x] 3.7 `make check` green, no carve-outs

> Applied 2026-09-21. Two allowlist entries were RETAGGED rather than removed, because
> reading them showed they are not what change 3 is about:
> - `services.validation` → PERMANENT. The pre-commit gate walks the paths it was handed
>   and checks each file's content; the walk is the job, same as the indexer.
> - `services.discovery` → `a2kay-641.4`. Its reads are spelled-out paths (the profile
>   kernel, the inbox), which is change 4's subject, not retrieval's.
>
> And one was found that change 2 should have taken: `evidence_verification_service` reads
> an indexed entity's `attachments` off disk — legitimately, since the list is nested and
> the indexer skips nested values, but it is a DOCUMENT read and belongs to
> `EntityStore.get`. Filed as `a2kay-641.9` rather than folded in here.

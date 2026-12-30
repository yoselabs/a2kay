# API experiment: three verbs through OpenAPI 3.1 to a typed TypeScript client

Bead a2kay-m41t (precondition a2kay-rer8), part of shelf epic shelf-hi4w. Strategy under test: RPC over HTTP, one verb
registry, OpenAPI 3.1 emitted from Pydantic, client from `openapi-typescript` + `openapi-fetch`.
Verbs: `entity_read` (polymorphic), `graph_query` (filters, pagination, big inputs), `entity_update` (a write with
real failure paths). Everything below was run in this worktree, 2026-12-01.

## Verdict

**Keep the contract and the generated types. Change the plan on three points; do not adopt the client as it stands.**

| abandon condition | answer | one line |
|---|---|---|
| The entity union cannot be narrowed in TS without hand types | **YES for entity kinds, NO for the unions that exist** | no kind union exists on the wire or in the models (ADR 0082); the real unions (single vs batch) narrow with no hand type once split per overload |
| More than one of the three verbs needs a per-verb HTTP override | **NO** | zero per-verb rules; one generic rule (an overload is an operation) and two per-code status entries |
| Any mutation leaves tsc green | **NO for fields the UI reads typed; YES for entity kinds** | 5 of 5 contract mutations fail tsc; a change to a kind cannot, because `fields` is open by design |
| Client plus glue is larger than the code it replaces | **YES** | about 330 hand-written lines (plus 17 KB vendored runtime) replace 22 lines of hand types |

## Finding 1 (read first): there is no entity-kind union to narrow

The bead assumed `contract/schema.json` lacked `oneOf` + `discriminator` on entity kinds. The wire has none to add:

- All 28 `anyOf` were `T | null`; zero were unions of objects. (Test added: none may appear.)
- `EntityRead` is one model. Kinds are vault ontology data (ADR 0026, 0082), `fields` is `dict[str, Any]`, and `type` is
  stripped from the wire (the `ref` carries it). ADR 0082 forbids the UI from naming a kind.
- A per-kind union would contradict an accepted ADR and could never be complete (a vault can add a kind).

Assumption (recorded for the owner): rer8 is re-scoped from "discriminator on entity kinds" to "make the schema say what the
wire says" (below). If the owner wants kind narrowing, ADR 0082 has to change first.

What was actually wrong, and fixed under rer8:

| defect | effect | fix |
|---|---|---|
| 13 wire models serialise through `@model_serializer ... -> Any` | `entity_read` and `graph_query` had schema `{}`: a generated client would type the two hardest verbs `unknown` | drop the return annotation; Pydantic then derives the schema from the fields |
| `type` and `id` are fields but never sent | the TS type promised two members the server never sends | `Field(exclude=True)` |
| the lean pass treats any string as "may be omitted" | `ref`, `edge` generated as optional | `min_length=1` on `ref` (6 models) and `edge` (2); the lean pass honours `minLength` |
| single and batch replies were one `anyOf` of two objects with no tag | every call site would have to narrow by hand | emitter reads `typing.get_overloads`: one operation per overload (`entity_read`, `entity_read_batch`); 5 of 33 api verbs have overloads |
| 5 `additionalProperties: true` | open objects typed as anything | allow-list with a reason each (`test_contract.py`); a new one fails the test |

Not fixed: members the wire omits are still typed `T | null` (`title?: string | null`), since the models say `None` and
the wire sends neither. Only `required` is lean. The client sees a null it will never get.

## Finding 2: the typed client found four wrong beliefs in the UI

The hand-written `types.d.ts` and `api(): Promise<any>` hid them. Switching ten call sites made tsc report 99 lines of
errors; after the shared types were replaced by generated ones, 18 remained. Each was a real mismatch:

| UI believed | wire says | consequence before |
|---|---|---|
| `entity.truncated` | `entity.meta.truncated` | the "body is shown in part" notice never showed |
| a bool field arrives as `true` (`due_approximate === true`) | the string `"true"` (checked over the real owner API) | the "due approximate" fact never showed; the test fixture used `true` too |
| `title: string` | `title` absent on a stub row | `undefined` rendered |
| a row's field value is a string | a string or a list of strings | `ownerFact` and `ago` got a list |

The first two are behaviour fixes now in the diff (`app.js`, `panels.js`, fixture `tests/panels.test.js`).

## Mutation test (contract change must fail tsc)

`backend/tools/openapi/mutate.py` edits a copy of `frontend/gen/openapi.json`, regenerates `api.d.ts` in a scratch copy of
`frontend/` and runs `tsc` (TypeScript 7.0.2).

| mutation | result |
|---|---|
| control, no change | tsc green |
| rename field `EntityRead.title` to `name` | **red**, 3 errors |
| drop field `EntityMeta.truncated` | **red**, 1 error |
| drop field `LinkRow.edge` | **red**, 5 errors |
| make `EntityRow.ref` nullable | **red**, 7 errors |
| rename request argument `graph_query.limit` to `max` | **red**, 4 errors |
| drop an entity kind | **not expressible**: kinds are not in the contract. A kind's field changing leaves tsc green, by ADR 0082 |

Run on the spec, not on a Pydantic edit: the Pydantic-to-spec step is covered by the committed-document drift test.
Only fields the UI reads through a typed path are protected; `fields[...]` is `unknown`.

## Error parity on the write (`entity_update`) and the reads

Same input over the agent surface (MCP tool) and over the experiment's HTTP adapter. The code is the typed error's `code`.
Test: `backend/tests/tools/openapi/test_openapi.py::test_a_failure_has_the_same_code_over_mcp_and_http`.

| verb | input | MCP code | HTTP code | HTTP status |
|---|---|---|---|---|
| entity_update | stale `version` | version_conflict | version_conflict | 409 |
| entity_update | no `version` | invalid_argument | invalid_argument | 400 |
| entity_update | unknown ref | not_found | not_found | 404 |
| entity_update | unknown argument | unknown_argument | unknown_argument | 400 |
| entity_read | unknown ref | not_found | not_found | 404 |
| graph_query | unknown type | unknown_type | unknown_type | 400 |
| graph_query | `limit: "many"` | invalid_argument | invalid_argument | 400 |

Parity holds because both surfaces call one FastMCP tool and one `ErrorEnvelope`; it was cheap. Two gaps in the existing
design: (1) the catalogue's classes name a `kind` but leave a2effect's `http_status` unset, so the "one total mapping to HTTP"
does not exist and the adapter writes it (kind to status, then two per-code entries); (2) `version_conflict` is kind
`policy`, which maps to 403, wrong for a stale write (409), and `not_found` is `input` (400, wants 404). Reads over HTTP
are byte-equal to the owner API's reply (test).

## Size: client plus glue against code replaced (lines, hand-written)

| added | lines | | replaced | lines |
|---|---|---|---|---|
| `tools/openapi/emit.py` (spec from registry) | 113 | | `Item`, `Page`, `EntityLink`, `Entity` in `types.d.ts` | 22 |
| `tools/openapi/adapter.py` (Starlette) | 88 | | `api()` in `app.js` | 0 (still serves the other 17 verbs) |
| `frontend/rpc.js` | 37 | | | |
| `frontend/gen/package.json` (second package) | 14 | | | |
| **glue total** | **252** | | | |
| `tools/openapi/mutate.py`, tests | 90 + 157 | | | |
| vendored `openapi-fetch.js` + `.d.ts` | 532 + 336 (17 KB) | | | |
| generated `api.d.ts`, `frontend/gen/openapi.json` | 1448, 2839 | | | |

At three verbs the glue is about ten times the code it replaces. The adapter is throwaway and does not replace
`owner_api.py` (118 lines, which already serves reads). Fixed costs dominate: the marginal verb costs about 7 lines in
`rpc.js`, and its types are free. Break-even needs the other 17 call-site verbs typed, and the types cut by only the
~214-line `types.d.ts` the verbs reach. Judgement: the size condition is met at this slice and probably not at scale,
but the saving is correctness (Finding 2), not lines.

## Pitfalls met (for the epic)

- `openapi-typescript` 7.13 crashes under TypeScript 7 (it drives the TS 5 compiler API). Fix: a second package
  `frontend/gen/` pinned to TypeScript 5.9.3, only for generation. `tsc` still runs on 7.0.2.
- `openapi-typescript` makes any member with a `default` required unless `--default-non-nullable false`; that flag is
  load-bearing, or lean replies are typed as always present.
- No bundler: `openapi-fetch` had to be vendored (like `d3-force.js`), plus `openapi-typescript-helpers` for its types.
- The adapter imports five private names from `a2kay.mcp.server` (`_WIRE`, `_argument_result`, `_descriptors_for`,
  `_a2kay_version`, `LeanReplyMiddleware`): the registry is not yet a seam a second surface can use without FastMCP
  types. This is the "descriptor leaks framework types" pitfall, observed.
- The write is not on the owner API (read-only, ADR 0103) and the UI never writes, so the write was driven in process,
  not through a UI call site. Idempotency and auth GOOD tests (14 to 17) were not exercised.
- `error.message` prefix matching in the UI (`startsWith("not_found")`) survives; the typed `code` is available but unused.

## Not run

Checks 1 to 5, 8 to 10, 12 (partly: no casts were added), 14 to 19 of the shelf's list. Spectral, oasdiff, drift gate
for `frontend/gen/openapi.json`, SSE, attachments, auth.

## Recommendation

1. Keep rer8 as re-scoped (it is correct and cheap): the opaque-schema fix alone is worth landing.
2. Adopt the generated types for the owner UI (replace `any` at `api()` call sites); that is where the four real bugs came from.
3. Do not add entity-kind narrowing; fix ADR 0082 first if wanted.
4. Decide the HTTP status mapping once, in the error catalogue (`http_status` per class), not in an adapter.
5. Delete the Starlette adapter and `mutate.py` when the shelf core lands; keep `emit.py`'s overload rule as the seed of the registry's contract.

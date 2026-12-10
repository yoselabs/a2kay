# How the web UI gets its typed API client: options, 2026-12-10

Status: adopted (2026-12-10): Orval 8.52.0 for schemas and types; hooks generated too from 2026-12-11 (ADR 0100, Hooks), through one hand-written validating mutator. Decision: [ADR 0100](../../adr/0100-generated-types-and-valibot-schemas-come-from-orval-not-hey-api.md).

Question (owner): valibot feels weird; is there a better generator, an official TanStack Query one, GraphQL, gRPC or JSON-RPC?
Facts below were read on 2026-12-10 from the npm registry, the GitHub API and the vendors' docs. "Untested" = no one ran it here.

## 1. What the problem is, measured

| Fact | Evidence | Consequence |
|---|---|---|
| The contract is small and read-only: 28 paths (`GET` and `POST` each), 104 schemas, 261 `anyOf`, 70 `additionalProperties`, no `allOf`, no discriminators | `contract/openapi.json` (3.1.0, 219 KB) | A generator only has to be right on `anyOf` + records + optionals |
| The UI calls about 13 verbs through 3 hand-written files (`api/client.ts` 65 lines, `reads.ts` 129 lines, `ontology.ts` 13) | `frontend/src/api/` | Generated query hooks save under 150 lines. They are not the prize |
| `gen/` is imported by 18 files (25 for types, 5 for valibot) | grep of `frontend/src`, `frontend/tests` | Swapping the schema generator touches 5 runtime files, plus 20 type imports if type names change |
| The data bug (T1) was a generator emitting `v.object({})` for `additionalProperties: anyOf`; the existing test asserted only "parses", not "keeps every key" for most samples | `frontend/tests/generated.test.ts`; only 2 hand-written cases check keys | The hole is the missing test, not only the tool. Any generator can regress the same way |
| hey-api 0.99.0 `latest` is dated 2026-06-22. No release in 5.5 months. Repo still gets issues (2026-12-09). The `next` tag last built 2026-09-30 | npm registry; GitHub API | Cadence stalled; the fix for T1 will not arrive soon |
| hey-api peer range is `typescript >=5.5.3 \|\| >=6.0.0`; it crashes on TS 7.0.2 (`ts.SyntaxKind` undefined). Issues #4235, #4507 open | [#4235](https://github.com/hey-api/openapi-ts/issues/4235), [#4507](https://github.com/hey-api/openapi-ts/issues/4507) | T2 (the TS 5 sidecar package) stays until hey-api ports off the compiler API. No date |
| Orval dropped the TS Compiler API and develops on TS 7 (2026-11-20) | [orval#4562](https://github.com/orval-labs/orval/issues/4562) | Orval needs no sidecar |

## 2. Options, one row each

Rating: ✅ do, ⚠️ spike first, ❌ refuse.

| # | Option | Replaces | Types and validation arise from | TS 7 / Vite 8 | Lean wire and ErrorEnvelope | Frontend files touched | Backend files touched | MCP/CLI single definition | Maturity | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| a1 | Keep hey-api, harden (round-trip test, pin) | nothing | OpenAPI → `types.gen.ts` + `valibot.gen.ts`, resolver override for records | Generator on TS 5.9 sidecar; app on TS 7 works. Vite plugin peer lists Vite 8 | Optional keys fine. Error handled by hand `apiGet` | 1 test file | 0 | Intact | 0.99.0, 2026-06-22, 5628 stars, 687 open issues, `latest` stale | ✅ now, as the floor |
| a2 | hey-api + its `@tanstack/react-query` plugin | `reads.ts` hooks | Same, plus generated `queryOptions` | Same TS 5 sidecar | Plugin wraps its own client; ErrorEnvelope needs a custom error type per op | about 6 (rewrite hooks, client, tests) | 0 | Intact | Same package | ❌ Adds a second generated layer on a package that is stalled; saves ~150 lines; does not fix T1 or T2 |
| b | openapi-typescript + openapi-fetch + openapi-react-query | `client.ts`, `reads.ts`, `types.gen.ts`, valibot | Types only (`.d.ts` from OpenAPI). No runtime validation at all | `openapi-typescript` peer `typescript ^5.x`; TS 7 issue #2841 open; last release 7.13.0 on 2026-02-11, `openapi-react-query` 0.5.4 on 2026-02-11 | Types say optional; nothing checks the wire. `error` typed per status | all 18 `@/gen` importers + 76 tests lose valibot | 0 | Intact | 8450 stars, no release in 10 months | ❌ Same TS 5 sidecar as today and drops the one guard against a wire drift. Worse than a1 |
| c | Orval 8.52 (`client: 'valibot'`, optionally `react-query` + `runtimeValidation`) | `valibot.gen.ts`, maybe hooks | OpenAPI → valibot schemas (`@orval/valibot`, new 2026-11-03) and types | Develops on TS 7 since 2026-11-20; node >=22.18. No sidecar. Vite not involved (CLI) | Maps `additionalProperties` to `v.record` or `v.looseObject`; `anyOf` supported. Failure type is `StandardSchemaError`, not `ValiError`, so `ApiError` code changes | `gen/` package removed (2 files), `client.ts`, `reads.ts` imports, `generated.test.ts`; names `vXxx` become Orval's | 0 | Intact | 8.52.0, 2026-12-05, 6690 stars, 22 open issues, 2 releases a week, MIT | ⚠️ Best replacement candidate. Valibot support is 5 weeks old; the `anyOf` + record case is untested |
| d | Kubb 5.40 (`@kubb/plugin-valibot` 0.4.14, `plugin-react-query` 5.14) | same as c | Plugins on one AST | TS 7 untested; valibot plugin is 0.x | Untested | as c | 0 | Intact | Releases daily (2026-12-10), 1875 stars; plugin-valibot is pre-1.0 | ❌ for now. Smaller base than Orval, valibot plugin 0.x. Fallback if c fails |
| e1 | Hand-rolled: a ~100-line script maps `contract/schema.json` to valibot | the generator | One script over pydantic's own JSON schema (`schema.json`, already committed) | No TS compiler needed; plain Node | Total control of records, optionals, errors | `gen/` removed, `gen/` script added (about 3 files) | 0 | Intact | We own it; two schema dialects (OpenAPI 3.1 vs `schema.json`) | ❌ Reinvents a parser for `$ref`, `anyOf`, nullable, recursion. This is the bug class again, with no community to find it |
| e2 | Types only from the generator; validation off; round-trip test over `contract/samples` | valibot | `types.gen.ts` only | Same as the generator chosen | No runtime check; a wire drift reaches components | 5 runtime files lose parsing | 0 | Intact | n/a | ⚠️ Honest fallback if every valibot output fails the spike. Loses the check at the boundary the backend guarantees only by tests |
| f | GraphQL (strawberry 0.345 on Python, graphql-codegen 8.0, urql 5 or TanStack Query) | the REST/OpenAPI path | A second schema (SDL) | Codegen is Node, TS 7 untested | GraphQL has `null`, not "absent"; the lean wire is lost. Errors go in `errors[]`, not `ErrorEnvelope` | whole `api/` layer plus query documents for 13 reads | New strawberry types mirroring about 45 pydantic models, a new endpoint, a resolver per verb | Breaks it: a 4th surface beside MCP, CLI, REST | Strawberry 4734 stars, weekly releases; codegen mature | ❌ Verbs are RPC-shaped and already typed. GraphQL buys field selection nobody needs for an owner-only read UI and costs a second schema kept in sync by hand |
| g | gRPC-Web / Connect (connectrpc 2.4.0, protobuf-es 2.17, connect-query 2.3.1) | REST and OpenAPI | `.proto` files per verb | JS side modern, TS 7 untested; Vite 8 untested | Proto3 has defaults, not omission: `""`, `0`, `[]` are indistinguishable from absent, which is the lean wire's whole point. `map<string, oneof>` for `str \| list[str]` fields is clumsy | the whole `api/` layer | 45 messages in `.proto`, a Connect server on FastAPI (`connectrpc` Python is 0.14.0, 2026-12-10, pre-1.0), a pydantic-to-proto mapping | Breaks it unless protos are generated from pydantic (no maintained tool) | Browser-native gRPC needs a proxy; Connect-over-HTTP works from plain files but the server side is pre-1.0 | ❌ Largest cost, weakest Python story, wire semantics wrong for lean omission |
| h1 | JSON-RPC + OpenRPC (`fastapi-jsonrpc` 4.1.0, `openrpc` 11.1.1, `@open-rpc/client-js` 2.1.0) | REST routes | OpenRPC doc; no maintained valibot or TanStack generator | n/a | Error object replaces `ErrorEnvelope`; absent fields fine | `api/` layer | Replace route layer on all 45 verbs | Possible (transport swap), but `contract.py`, the samples and ADR 0093 change | Small ecosystem; codegen to TS thin | ❌ Swaps a transport to fix a generator. Gains nothing on validation |
| h2 | tRPC / oRPC (TS servers) | REST | Inferred from a TypeScript router | n/a | n/a | Whole UI | The backend is Python; the server must be TypeScript | Breaks it | tRPC 11.36.9 (2026-12-09), oRPC 1.17.3 (2026-12-01) | ❌ Impossible by construction: types flow from a TS server |
| i | "Official TanStack Query generator" | n/a | n/a | n/a | n/a | n/a | n/a | n/a | TanStack ships none. `@tanstack/openapi-react-query` returns 404 on npm; `openapi-react-query` is the openapi-ts org's, not TanStack's | ❌ Does not exist (checked npm 2026-12-10). The nearest are the hey-api and Orval plugins (a2, c) and Kubb (d) |

## 3. Ranked

| Rank | Option | Why |
|---|---|---|
| 1 | a1 now, c as the replacement spike | The round-trip test is needed under every generator. Orval is the only candidate that removes T2 and is actively released |
| 2 | c Orval | Fixes T2 (TS 7 native), has maintainers answering within days, handles open-union records in core since 2026-12-01 ([#4653](https://github.com/orval-labs/orval/pull/4653)) |
| 3 | e2 types only | Fallback if valibot output fails the spike |
| 4 | d Kubb | Fallback to c |
| 5 | a2, b, e1 | Each costs more than it returns |
| 6 | f, g, h1, h2, i | Refused; see table |

## 4. Why not change the transport

| Claim | Reason it fails |
|---|---|
| "GraphQL, gRPC, JSON-RPC fix valibot" | They replace the contract, not the validator. You still need runtime checks of what arrives, and you gain a second description of 45 verbs next to pydantic |
| "One definition feeds MCP, CLI, API" | Today pydantic models feed all three and `contract/openapi.json` is derived. Any option in f, g, h adds a model-to-X mapping on every verb |
| "Lean wire survives" | Only REST + JSON does. Proto3 and GraphQL both erase the absent-versus-empty distinction |
| "Plain files, no Node at runtime" (ADR 0098) | All options keep it except gRPC-Web, which needs a proxy |

## 5. What each valibot generator must pass

| Case | Why it matters here | hey-api 0.99.0 | Orval 8.52 |
|---|---|---|---|
| `additionalProperties: {anyOf:[string, array of string]}` kept as `v.record(v.string(), v.union(...))` | The T1 bug; row `fields` | ❌ emits `v.object({})` without our override | Untested |
| `additionalProperties: {$ref}` | `args` in discovery calls | ❌ same | Untested; docs say records map to `v.record` |
| `anyOf [X, null]` optional keys under lean wire | Absent fields | ✅ (per current tests) | Untested |
| `ErrorEnvelope` parse on 403 sample | Refusals | ✅ via `vErrorEnvelope` | Untested; error class differs (`StandardSchemaError`) |
| Output equal to input (no key stripped) on all 21 samples | The data-loss test | ❌ not asserted today | Untested |

## 6. Recommendation (one)

**Spike Orval for schemas and types only (`client: 'valibot'`), keep the hand-written `apiGet`/`apiPost` and hooks. Switch only if the round-trip test passes. If it fails, stay on hey-api (a1) with the new test, and revisit when hey-api ships TS 7 support.**

Why keep the hand client: 13 read verbs, 1 error path, already tested. A generated client adds a layer and changes nothing on T1 or T2.

### First step, one day, pass/fail

| # | Step | Detail |
|---|---|---|
| 1 | Write the control test first, on the current hey-api output | `frontend/tests/generated.test.ts`: for every `contract/samples/*.json` (21 files, refusals included), `v.parse(schema, sample)` and assert `expect(output).toEqual(sample)` (deep equal, so a stripped key fails). Add a `fields` record with a list value and a `$ref` record case. Must pass on hey-api today |
| 2 | Generate with Orval into a scratch folder | `frontend/gen-orval/` (not committed), `pnpm add -D orval` under TS 7 in `frontend/`, no sidecar. Config: `input: ../contract/openapi.json`, `output: { client: 'valibot', target: <scratch> }`, `override.valibot.generateReusableSchemas: true` |
| 3 | Point the same test at the Orval schemas | One mapping from sample name to schema name (`schemaOf` already does it) |
| 4 | Request round-trip | `apiGet('graph_activity', <orval schema>)` against a `fetch` stub that serves the sample; assert the typed result and that a 403 sample becomes `ApiError` |
| Pass | Every sample deep-equals its parsed output, the round-trip passes, `tsc` on TS 7 is clean with no `gen/` sidecar | Then plan the swap (5 runtime files, drop `frontend/gen/`, the `generated-ui-api-types` gate step regenerates with Orval) |
| Fail | Any key stripped, or a TS 7 crash | Record the exact case, keep a1, file upstream, retry Kubb (d) in one more day or accept e2 |

Do not delete the resolver override or `frontend/gen/` until the Orval run passes step 1 to 4.

## 7. Not verified

| Item | Status |
|---|---|
| Orval output on `anyOf`-valued `additionalProperties` and `$ref` records | Untested (the spike) |
| Orval, Kubb, openapi-typescript on this exact 3.1.0 document | Untested |
| Kubb TS 7 support | Untested; npm shows daily releases |
| hey-api roadmap for TS 7 | Issues #4235 and #4507 are open; no date found |
| Whether `contract/schema.json` and `openapi.json` agree on all `anyOf` | Not checked |
| Any claim about Connect-Python server behaviour under FastAPI | Not tested; version only |

## 8. Sources (read 2026-12-10)

| Source | URL |
|---|---|
| hey-api releases | https://github.com/hey-api/openapi-ts/releases |
| hey-api TS 7 crash | https://github.com/hey-api/openapi-ts/issues/4235 |
| hey-api TS 7.1 | https://github.com/hey-api/openapi-ts/issues/4507 |
| npm: `@hey-api/openapi-ts` 0.99.0 (2026-06-22), peer `typescript` range | https://registry.npmjs.org/@hey-api/openapi-ts |
| Orval, TS 7 and Compiler API dropped | https://github.com/orval-labs/orval/issues/4562 |
| Orval valibot client | https://github.com/orval-labs/orval/pull/4421 |
| Orval reusable valibot schemas | https://github.com/orval-labs/orval/pull/4467 |
| Orval open unions | https://github.com/orval-labs/orval/pull/4653 |
| Orval valibot docs | https://orval.dev/docs/guides/valibot |
| openapi-typescript TS 7 | https://github.com/openapi-ts/openapi-typescript/issues/2841 |
| Kubb | https://github.com/kubb-labs/kubb |
| Connect ES | https://github.com/connectrpc/connect-es |
| Connect Python | https://github.com/connectrpc/connect-python |

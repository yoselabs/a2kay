---
id: 0100
title: Generated types and valibot schemas come from Orval, not hey-api
statement: The UI's TypeScript types and valibot schemas are generated from contract/openapi.json by Orval 8.52.0 (pinned exactly, run from frontend/ on TypeScript 7, no second package); the query hooks are generated too (see Hooks), every reply validated through the generated schemas by one hand-written mutator; the generated-keys test guards that no schema drops a key.
concerns: [ui]
status: accepted
decided_by: owner
updated: 2026-12-11
---

# 0100 — Generated types and valibot schemas come from Orval, not hey-api

## Context

ADR 0098 item 5 makes `contract/openapi.json` the source of the UI's types and valibot schemas, and a2kay-lsdg.2 chose
`@hey-api/openapi-ts` 0.99.0 for it. Three faults showed up (milestone review, `docs/design/milestone-review-2026-12.md`, T1 and T2):

- It crashes on TypeScript 7 (`ts.SyntaxKind` is undefined: it drives the TypeScript 5 compiler API). The generator therefore lived in
  a second package, `frontend/gen/`, with its own lockfile and a TypeScript 5.9.3 pin, beside an app on TypeScript 7.0.2.
- Its valibot output emitted `v.object({})` for an object whose `additionalProperties` is a union or a `$ref`
  (`dict[str, str | list[str]]`), and valibot strips every key of such an object. Row `fields` came out empty with no error and
  no test noticed (a2kay-lsdg.20). A resolver override patched it by overwriting generator internals.
- Its last release was 2026-06-22, so none of this would be fixed soon.

The owner decided on 2026-12-10, after a spike, to replace it. Options and facts: `docs/design/web-ui/api-contract-options-2026-12.md`.

## Decision

1. **Orval 8.52.0 generates the types and the valibot schemas**, nothing else: no hooks, no fetch client. Config:
   `frontend/orval.config.ts`; run `pnpm --dir frontend run gen`; output `frontend/src/gen/types.ts` and `frontend/src/gen/valibot.ts`,
   committed. The pin is exact: Orval releases about twice a week, so its output can change between versions, and the gate step
   `generated-ui-api-types` regenerates and diffs.
2. **One package, one TypeScript.** Orval needs no TypeScript of its own; `frontend/gen/` and the TypeScript 5 pin are gone.
3. **The client and the hooks stay hand-written** (`shared/api/client.ts`, `reads.ts`, `ontology.ts`). `apiGet` and `apiPost`
   parse every reply through its generated valibot schema and turn a refusal into `ApiError`; the nine hooks the UI uses are
   about 110 lines. A generated client would replace that with its own error type and a second generated layer, to save those lines.
4. **The standing guard** is `frontend/tests/shared/api/generated-keys.test.ts`: every recorded reply in `contract/samples/` (21,
   the refusal included) must come out of its schema with every key it went in with, and a `fields` record and a discovery `args`
   record are checked by hand. A schema that strips or empties a key fails the gate. It passes on hey-api's output and on Orval's;
   with the records replaced by `v.object({})` it fails.
5. **Component names and types.** A schema is named as its component (`FindPage`), not `vFindPage`; the UI imports component
   types (`UiModel`), since Orval emits no per-operation type alias.

## Why

- The spike measured both generators on the same contract: 21 of 21 samples parse with every key on both; Orval's output
  equals hey-api's on all 20 replies; the request round trip (typed reply, the 403 `entity_read_withheld` as `ApiError` with its
  hint, a non-envelope 500, a reply that does not fit throws `ValiError`) passes on both; `tsc` on TypeScript 7.0.2 is clean.
- Orval runs on TypeScript 7.0.2, so the second package and its pin go, and Orval needs no override for the record case.
- The owner keeps valibot: the wire is guaranteed by tests only, and the schema is the one check at the boundary.

## Known costs

- A recursive `KindField` becomes `v.unknown()` for its nested `fields` (Orval warns "Circular $ref"): the nested level is
  not validated, the keys are kept, the type is unaffected.
- Orval rejects `[` in a component key, and pydantic names a generic `Page[EdgeRow]`. A transformer in `orval.config.ts`
  renames it to `PageEdgeRow` in memory; the contract and the backend keep the pydantic name.
- Orval has no client-less mode: the types project writes an operations file, thrown into the temp folder and never read.
- The `*Args` components are plain objects, not strict (hey-api's were strict). The UI uses them only as input types; the
  strict forms exist as `<Verb>Body` and `<Verb>QueryParams`.
- Output is larger in valibot (descriptions are kept) and smaller in types: 138880 bytes against 127044.

## Rejected

- Keep hey-api with the override: the TypeScript 5 package stays, the override stays, and the generator is stalled.
- TanStack's own generator: TanStack ships none (`@tanstack/openapi-react-query` does not exist on npm, 2026-12-10).
- GraphQL, gRPC or JSON-RPC: each adds a second schema beside the MCP verbs and the command line, and loses the lean wire
  of ADR 0085, to solve a typing problem the OpenAPI already solves.
- `openapi-typescript` with `openapi-fetch`: types only, no runtime check, and the same TypeScript 5 constraint.
- Kubb, and a hand-rolled generator: untested here.
- Orval's `react-query` client with `runtimeValidation`, or hey-api's TanStack plugin: it replaces the hand-written client for
  a saving of under 150 lines, and changes the error type (`StandardSchemaError`).

## Hooks (2026-12-11, a2kay-lsdg.22)

Supersedes decision items 1 and 3 and the last Rejected line: Orval now also writes the TanStack Query hooks. Spike: scratch
`spike-orval-hooks`, results in the bead.

- **Config** (`frontend/orval.config.ts`): `client: "react-query"`, `httpClient: "fetch"`, `mode: "tags-split"` (one file per tag,
  `src/gen/api/<tag>/<tag>.ts`; the valibot schemas stay one file, `src/gen/valibot/index.valibot.ts`; an area imports the tag it reads,
  and unused hooks tree-shake), `override.mutator` (`apiFetch`) with `includeSchemaInArguments` and `fetch.runtimeValidation`,
  `fetch.includeHttpResponseReturnType: false` (the hook returns the payload, not `{data, status, headers}`), `query.useQuery: true`
  (the POST reads are queries), `query.options.staleTime` 15 s globally and 60 s for `graph_doctor` and `ontology_ui`, and
  `useInfinite` on `graph_query` with the cursor in the body. A transformer drops the POST twin of every verb that has a GET (20 verbs).
- **The mutator** (`shared/api/mutator.ts`, merges the old `apiGet`, `apiPost` and `ApiError`): parses the reply by the schema
  Orval passes it; a reply that does not fit is a `ValiError`, a refusal an `ApiError` with the typed code, a non-envelope body an
  `ApiError` `http_error`. It is required: Orval's own runtime validation throws `StandardSchemaError`, never `ValiError`, and
  turns a 403 into a plain `Error` or an unthrown envelope, never `ApiError`.
- **Hand-written** (`shared/api/reads.ts`): `useFinds` (`useQueries` over the generated `queryOptions`) and `useFindPages` (the generated
  infinite hook with `initialPageParam` and `getNextPageParam`: Orval writes a configured `getNextPageParam` as a string).
- **Gate**: `generated-ui-api-types` copies the mutator beside the temp folder before it runs, so the generated relative import matches.
  `src/gen/**` stays out of Biome, knip and dependency-cruiser. The key-intact test now reads each recorded reply through its generated
  fetcher, so it guards the schema as wired.
- **Measured**: Orval had 68 stable 8.x releases in 11 months (5 to 13 a month), so the version stays pinned exactly and the output
  committed. Generated hooks carry four overloads each: `src/gen/api` is about 4,000 lines. Bundle with the UI's hooks: +2.7 KB of
  632 KB (gzip +0.9 KB). Query keys changed shape (`['POST', '/v1/graph_query', args]`); nothing asserts one.

## History

- 2026-12-11: hooks added (a2kay-lsdg.22), see Hooks. Items 1 and 3 above are superseded by it.
- 2026-12-10: owner decided after the spike (`docs/design/web-ui/api-contract-options-2026-12.md`). Replaces the generator of
  ADR 0098's history line for a2kay-lsdg.2; ADR 0098 item 5 stands.

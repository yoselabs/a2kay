## Mapping (measured over P126, 2026-10-03)

| P126 kind | v2 kind | fields |
|---|---|---|
| project (readme) | project | already in the vault: not drafted |
| finding | signal | `date` ← `observed`, else `created`; `strength` ← `status`: single-source/active → reported, multi-source/confirmed → documented, contested/derived/blocked → asserted; `waves`/`waves_referencing` W → `evidence`; `supersedes` F → the target's `superseded_by`; body sections `## Evidence` ← `evidence`, `## Caveats` ← `conditions` |
| hypothesis | claim | — |
| opportunity | option | — |
| decision | decision | `date` ← `decided`, else `created` |
| wave, campaign-wave | artifact | `status`: complete → delivered |
| anything else | artifact | — |

`probes`, `probe`, `kills`, `damages`, `supports` on a finding name probe and opportunity rows of `probes/_register.md` and `opportunities/_register.md`, not files, and no signal field holds them: they stay under `extra.k_frontmatter`, not reported as dangling.

Left in K: the 5,100 non-markdown files (scrape dumps, scripts), `campaign/W*-raw/`, `.claude/`, derived `_index.md`.

## Decisions

- **D1. The vault's sources are not drafted again.** Every `k_source` the vault holds — a singleton or a fan-out (`log/observations-2026-05.md` became three journal entries) — is skipped and reported. The July pass chose those kinds by hand (risks as register items, registers as registers); a fresh entry of another kind under the same `k_source` would either fail or replace it. The 36 sources K edited since are a separate step for the whole remaining migration (89 files), not this change.
- **D2. A field no v2 field holds becomes a body section when it is content.** A finding's evidence is verbatim quotes with their source and date; under `extra` only, search and readers would never see it.
- **D3. Rows of a K register are not invented as entities.** Findings name ~140 probe and ~50 opportunity rows; making register items of them is new design, not this conversion.
- **D4. Relationship notes stay out.** `registers/people/wife.md` and `risks/R002-*` are in the vault's exclude list; no tool opens them.
- **D5. A required value the source lacks is not made up.** Three finding stubs say `created: unknown` and nothing else dates them; a signal needs `date`. A date-typed value that does not parse is dropped, and a file left without a plain field its kind requires is filed as an artifact and reported.

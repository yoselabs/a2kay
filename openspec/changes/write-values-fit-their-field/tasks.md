## 1. Tests first

- [x] 1.1 Router scenarios for the three reviewer cases: `arrived_at: 12345`, `about: "not-a-list"`, `absorbed_into: "decisin/188"`
- [x] 1.2 Type scenarios: partial dates accepted; int/bool/string refused with `expected`; a stored bad value does not block an unrelated update; enum findings carry `allowed`
- [x] 1.3 Link scenarios: explicit ref to a missing entity refused with candidates; misspelled kind refused with the meant entity; unmatched name stored as plain text, reported, and absent from `broken_refs`; a held value kept as stored
- [x] 1.4 Unit tests: the `kay-time` format, `validate_input`, the fuzzy suggestion helper

## 2. Implementation

- [x] 2.1 `core/field_schema.py`: `datetime` compiles to one `kay-time` format backed by `time_interval.interval`
- [x] 2.2 `ValidationService.validate_input`: `wrong_type` over the sent fields, link fields excluded; enum findings carry `allowed`
- [x] 2.3 `refuse_blocked` spreads a finding's facts into its `details.findings` entry
- [x] 2.4 `LinkResolver.resolve_input`: `link_not_found` for explicit refs to nothing and for address-shaped unknown kinds; unmatched names stored bare and returned as waits; held values kept as stored
- [x] 2.5 `EntityRouter.create`/`update`: run the input check, refuse once with every finding, report waits in `warnings`
- [x] 2.6 `adopt_inbox`: an answer the write refuses is cleared, so the ask is open to the owner again
- [x] 2.7 Existing tests updated where they pinned `[[name]]` waits or missing-ref writes

## 3. Done

- [x] 3.1 `npx -y @fission-ai/openspec validate write-values-fit-their-field --strict`
- [x] 3.2 `make check` green

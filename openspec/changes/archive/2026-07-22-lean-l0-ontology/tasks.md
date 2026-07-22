Tests-first (AGENTS.md §2): each implementation task is preceded by the test that fails
without it. `make check` green at the end of every numbered group.

Root-cause fix for a ceiling raised three times. Measured before starting:
`ontology` 3675 + `where_to_look` 1036 = 4711 of 6291 chars (75%).

## 1. The lean type line

- [x] 1.1 Test: at L0 each `ontology` entry carries `name`, `when_to_use`, and
      `location`, and carries none of `shape` / `required_relations` / `composition`.
- [x] 1.2 Test: at L1 (`detail=True`) every entry carries all of them — L1 is a strict
      superset of today's L0 (design D4).
- [x] 1.3 Test: `location` on the type line equals what `where_to_look` reports for that
      type, so the merge cannot drift from the section it replaces.
- [x] 1.4 Add `location` to `TypeLine`, make the structural fields optional, and tier
      `ontology_section` on `detail`. **Built as a nested optional `structure` sub-model
      rather than three optional fields: pydantic serializes an unset optional as an
      explicit `null`, so three across 18 types cost ~990 chars — most of the saving
      this change exists to make. One nesting costs ~330 and names the tier.**

## 2. The default manifest

- [x] 2.1 Test: `where_to_look` is absent from the default manifest.
- [x] 2.2 Test: `where_to_look` IS returned when named in `sections`, and at L1 —
      nothing that asks for it loses it (design D2).
- [x] 2.3 Wire the section rule in `meta.intro`.

## 3. The budget

- [x] 3.1 Test: the L0 manifest serializes below the ceiling with the shipped ontology
      and entities present. **Set to 5500, not the 5000 estimated before implementation:
      measured 4686 empty / 5125 loaded. The estimate missed the ~306 chars of
      `"structure":null`. Still a 1300-char drop from 6800, and set DOWN from a measurement
      rather than nudged up to fit.**
- [x] 3.2 Test: the `ontology` section is under 65% of the manifest — the assertion that
      attributes a future regression instead of absorbing it (design D3).
- [x] 3.3 Replace the three-times-raised ceiling and its accreted comment with the two
      assertions and a note on what the next real conversation is (a menu that pages or
      scopes to kinds in use, at roughly 30 kinds).

## 4. Close out

- [x] 4.1 Update `docs/backlog.md`: the L0/L1 split entry is resolved; record the
      measured before/after and the ~30-kind horizon.
- [x] 4.2 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1).

## Follow-up the measurement turned up

`stats` is now the second-largest section (584 chars) because `per_type` lists every
registered kind including the ones with zero entities — on a fresh vault that is 18
lines of `count: 0`. Reporting only non-zero kinds plus the total would cut most of it
and is better information. Logged in `docs/backlog.md`; deliberately not done here,
because this change is about the type menu and a change that quietly widens is how a
budget stops meaning anything.

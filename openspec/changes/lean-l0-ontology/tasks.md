Tests-first (AGENTS.md §2): each implementation task is preceded by the test that fails
without it. `make check` green at the end of every numbered group.

Root-cause fix for a ceiling raised three times. Measured before starting:
`ontology` 3675 + `where_to_look` 1036 = 4711 of 6291 chars (75%).

## 1. The lean type line

- [ ] 1.1 Test: at L0 each `ontology` entry carries `name`, `when_to_use`, and
      `location`, and carries none of `shape` / `required_relations` / `composition`.
- [ ] 1.2 Test: at L1 (`detail=True`) every entry carries all of them — L1 is a strict
      superset of today's L0 (design D4).
- [ ] 1.3 Test: `location` on the type line equals what `where_to_look` reports for that
      type, so the merge cannot drift from the section it replaces.
- [ ] 1.4 Add `location` to `TypeLine`, make the structural fields optional, and tier
      `ontology_section` on `detail`.

## 2. The default manifest

- [ ] 2.1 Test: `where_to_look` is absent from the default manifest.
- [ ] 2.2 Test: `where_to_look` IS returned when named in `sections`, and at L1 —
      nothing that asks for it loses it (design D2).
- [ ] 2.3 Wire the section rule in `meta.intro`.

## 3. The budget

- [ ] 3.1 Test: the L0 manifest serializes below **5000** (down from 6800) with the
      shipped ontology and entities present.
- [ ] 3.2 Test: the `ontology` section is under 60% of the manifest — the assertion that
      attributes a future regression instead of absorbing it (design D3).
- [ ] 3.3 Replace the three-times-raised ceiling and its accreted comment with the two
      assertions and a note on what the next real conversation is (a menu that pages or
      scopes to kinds in use, at roughly 30 kinds).

## 4. Close out

- [ ] 4.1 Update `docs/backlog.md`: the L0/L1 split entry is resolved; record the
      measured before/after and the ~30-kind horizon.
- [ ] 4.2 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1).

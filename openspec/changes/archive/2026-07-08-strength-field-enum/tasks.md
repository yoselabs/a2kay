## 1. Constrain the strength field

- [x] 1.1 Add `enum: [corroborated, documented]` to the `strength` field in
  `bootstrap/packs/kernel/ontology/artifact.yml`.

## 2. Tests

- [x] 2.1 An authored out-of-tier `strength` (e.g. `authoritative`) raises a
  validation finding.
- [x] 2.2 An in-tier `strength` (`corroborated`) still validates clean, and an
  absent `strength` still validates clean (guard against over-constraining).
- [x] 2.3 `ontology.describe` for `artifact` reports the `strength` field's allowed
  values `[corroborated, documented]`.

## 3. Gate

- [x] 3.1 `make check` green across the codebase.

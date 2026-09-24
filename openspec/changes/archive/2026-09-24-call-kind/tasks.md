## 1. Widen the date-derived placeholder rule

- [x] 1.1 `_DATE_ID_RE` matches a `YYYY-MM-DD` prefix followed by a separator or end
- [x] 1.2 Test: `2026-08-20_16-30-33Z` derives `yyyy=2026`, `mm=08`
- [x] 1.3 Test: `2026-08-20` (journal) derives the same as before
- [x] 1.4 Test: `2026-08-201` derives nothing

## 2. Ship the kind

- [x] 2.1 `kernel/ontology/call.yml` — leaf, `body: expected`, `supports_statements`
- [x] 2.2 `kernel/templates/call.md`
- [x] 2.3 `call` added to `kernel/pack.yml`

## 3. Prove it

- [x] 3.1 Test: a `call` with no parent creates, validates and lands under `Calls/yyyy/mm/`
- [x] 3.2 Test: an empty body raises `body_policy`
- [x] 3.3 Test: `composition()` is empty — nothing is a child of a call
- [x] 3.4 Test: a `project` reference field becomes a `references` edge
- [x] 3.5 Test: the k pack inherits `call` from the kernel

## 1. Audited resource handlers

- [x] 1.1 Write a failing test that, with an audit emitter wired, reading `kay://entity/{kind}/{id}` appends exactly one activity record with a success result under a resource verb name distinct from `entity.read`.
- [x] 1.2 Write a failing test that a failed resource read (missing id → `NotFoundError`) appends one record with an error result label, and that reading the `kay://entity` index and a `kay://entity/{kind}` browse each append one record under their own resource verb names.
- [x] 1.3 Write a failing test that without an emitter the resource read still returns content and appends no record.
- [x] 1.4 Add an optional `audit: AuditEmitter | None = None` parameter to `register_entity_resources` and decorate each of the three handlers with `@audited("resource.entity.<tier>", emitter=audit)` (resource decorator outside, audited inside).

## 2. Wire + verify

- [x] 2.1 Pass `c.emitter` into `register_entity_resources` from `app_from_components`.
- [x] 2.2 Confirm FastMCP template binding still works (the audited-wrapped handlers keep their `(kind)` / `(kind, id)` signatures) — existing resource tests stay green.
- [x] 2.3 Run the full `make check` (ruff + format + ty + a2lint + pytest) green with no carve-outs; handlers async via `asyncio.run` in tests (not pytest-asyncio).

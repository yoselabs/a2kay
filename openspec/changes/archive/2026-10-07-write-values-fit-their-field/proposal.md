## Why

The 2026-10-06 cold-agent review (agent E) wrote invalid data into the owner's only knowledge
store, and nothing said so:

- `update(fields={"arrived_at": 12345})` stored an int in a `datetime` field. A wrong type is a
  `type_coerce` finding, and `type_coerce` warns, so the write went through.
- `update(fields={"about": "not-a-list"})` stored a scalar in a `list[link[…]]` field, as the
  waiting link `[[not-a-list]]`: one more broken ref, read back as `{ref: null}`.
- `update(fields={"absorbed_into": "decisin/188"})` (a misspelled kind) stored the waiting link
  `[[decisin/188]]` with `warnings: []` and `unresolved_mentions: []`.

A wrong enum value, by contrast, is refused with the valid values. Every other declared type
should be held the same way on a write.

The write path also creates broken refs on its own. `graph.broken_refs()` counts a waiting
`[[…]]`, and a write stores every name that binds to nothing as `[[name]]`. The owner's rule is
zero broken refs. The lift (`services/migration/lift.py`, `_kept`) deliberately keeps unmatched
attendee names as plain text in a call's link fields, and plain text in a link field is a
waiting `frontmatter_ref`, which is not a broken ref. A verb write should store such a name the
way the lift does.

## What Changes

- **A value a write sends must fit its field's declared type.** This is a new `wrong_type`
  check over the fields a `create` or `update` sends, and it blocks. It covers `datetime`
  (`YYYY`, `YYYY-MM`, `YYYY-MM-DD` or an ISO instant, the forms the read side and `find`
  accept), `int`, `bool`, `string`, list against scalar, and nested items. Each finding names
  the field and the expected form (`details.findings[].expected`).
- **A scalar sent for a list field is refused, not wrapped.** Reads stay lenient: an old file
  holding a scalar in a list field still reads as one item.
- **A link value sent by a write must name an entity that can be found.**
  - An explicit `type/id` (also `[[type/id]]`, `[[type/id|label]]` or `{ref, title}`) of a
    registered kind that names no entity is refused (`link_not_found`). The refusal lists the
    closest entities of that kind as candidates.
  - An address-shaped value whose kind is not registered (`decisin/188`) and that no entity
    answers to as a name is refused (`link_not_found`). The refusal lists the closest kinds and
    the entity the corrected address names, if there is one.
  - A name with one match binds to it, and a name with several is `ambiguous_ref`. Both are
    unchanged.
  - A plain name with no match is stored **as plain text** (no brackets) and reported in the
    write result's `warnings`. It waits as a `frontmatter_ref` and binds when an entity that
    answers to it appears. It is never a broken ref.
  - A value the entity already holds in that field is kept as stored, whatever it is. A read
    sent back and the lift's kept names write unchanged.
- `datetime` fields compile to one format, backed by `time_interval.interval`, so a vault
  `YYYY-MM` no longer warns `type_coerce`.
- An `invalid_value`/`invalid_status` finding carries `allowed`. Every finding a refusal lists
  carries its facts beside `{check, field, reason}`.

The new checks run only on what a verb write sends. `validate_entity` is still what the
store, doctor, reindex, watcher and sync gate run over whole files. Its severities are
unchanged, so a file written before this rule still reads, indexes and passes the gate. An
update of one of its other fields is not refused for that file's old values.

## Capabilities

### Modified Capabilities

- `validation-service`: the write-input check (`wrong_type`), the datetime format, and facts on
  refused findings.
- `id-links`: write-time resolution refuses explicit refs that name nothing, and stores
  unmatched names as plain text.
- `self-correcting-errors`: field refusals that carry the kind include `wrong_type` and
  `link_not_found`.

## Impact

- `services/validation.py` (`validate_input`, datetime format, enum facts),
  `core/field_schema.py` (time format), `services/link_resolution.py` (refusals, plain-text
  waits, stored values kept), `services/entity_store.py` (facts in findings), `routers/entity.py`
  (runs the input check, reports waits), a shared fuzzy-suggestion helper.
- Jobs write through the same verbs. `adopt_inbox` applies an owner's answer, and an answer
  naming no entity is now refused, so the job clears that answer and the ask is open to the
  owner again, instead of the sweep failing on it every run.

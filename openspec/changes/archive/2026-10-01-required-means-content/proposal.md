## Why

A required field passed when its key was present, whatever it held. A project created with
no title got `title: ""` from its template (`title: "{{ title }}"` renders blank) and was
saved, named `Projects/007-7/`, and passed the doctor. Owner decision 2026-10-01: a required
field means there is content, for every field of every kind.

## What Changes

- `required_field` fires when a required field is absent, `null`, a string that is empty or
  only whitespace, an empty list or an empty mapping. `0` and `false` are values and pass.
- Applies wherever validation runs: create, update, the gate and the doctor.

## Capabilities

### Modified Capabilities

- `validation-service`: what counts as a present required field.

## Impact

- `services/validation.py` `_check_required_fields`.
- kay-vault: no entity has an empty required field today (checked 2026-10-01), so nothing to
  repair.
- Tests that create an entity of a kind with a required field and no value for it now fail
  the create, as they should; they supply the value.

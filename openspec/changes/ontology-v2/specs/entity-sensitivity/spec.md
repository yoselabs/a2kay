## Purpose

A kernel `sensitivity` field on every entity so private material (health, relationships) is marked in the data itself rather than in an agent's memory file.

## ADDED Requirements

### Requirement: Every entity may be marked private

Every kind SHALL accept a `sensitivity` field with enum `normal | private`, default `normal`. A `person` carrying a `relationship` block SHALL default to `private`.

#### Scenario: Default is normal
- **WHEN** a signal is created without `sensitivity`
- **THEN** reading it shows `sensitivity: normal` as a default value and the file does not store the key

#### Scenario: A relationship makes a person private
- **WHEN** a person is created with a `relationship` block and no `sensitivity`
- **THEN** the person is stored with `sensitivity: private`

### Requirement: Private entities stay out of broad reads

`search`, `list` and the `intro` summary SHALL omit entities whose `sensitivity` is `private` unless the caller passes `include_private: true`. A read of a private entity by its address SHALL succeed.

#### Scenario: Search hides a private entity
- **GIVEN** a private person "Sam Okoro"
- **WHEN** `search` runs for "Okoro" without `include_private`
- **THEN** the person is not in the results

#### Scenario: Direct read works
- **WHEN** the private person is read by `type` and `id`
- **THEN** the entity is returned

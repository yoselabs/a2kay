## ADDED Requirements

### Requirement: A row's related says what it left out, and ranks a child last

A text row's `related` SHALL rank, among the entities also in the page, a child of the row
(`contained_in`, `in`) after the others. When the row has more linked entities than `related`
names, the row SHALL carry `related_more`: how many more; `find(backlinks_of=…)` and
`find(outgoing_of=…)` list them. When `related` names them all, `related_more` SHALL be absent.

#### Scenario: A row counts the linked entities it did not name

- **GIVEN** project `1` "Quillback" whose body mentions six projects
- **WHEN** `find(text="Quillback")` is called
- **THEN** project `1`'s row has three `related` and `related_more` 3

#### Scenario: A linked result comes before a child

- **GIVEN** project `1` "Quillback factory" with three child decisions titled "Quillback step …",
  and project `79` "Quillback pilot" whose body mentions project `1`
- **WHEN** `find(text="Quillback")` is called
- **THEN** project `1`'s first `related` is project `79`

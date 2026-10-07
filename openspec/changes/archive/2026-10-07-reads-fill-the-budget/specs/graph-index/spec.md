## MODIFIED Requirements

### Requirement: A query can count its rows by one field

`query` (`find`) SHALL accept `facet`: one field name the `where` rules would accept as a key,
or `type`. With `facet`, the page SHALL carry `facets = {field, values}`, where `values` holds
up to 20 `{value, count}` over the whole match set — not only the rows `limit` keeps — ordered
by count descending, then value, and `truncated: true` when the field has more values than
`values` lists (absent otherwise), so the counts of a single-valued field add up to `total` or
say they do not. A link field's value SHALL be its ref, with `title` the entity's title (a value
the call may not see has none); a list field SHALL count
each element; entities with no value SHALL be counted under the value `null`. With `text`, the
counted set SHALL be the `name` and `text` rows. A `facet` that names no filterable field SHALL
fail `invalid_argument` with `details.argument == "facet"` and `details.allowed`.

#### Scenario: counts by status over the whole set

- **GIVEN** seven captures `new`, three `parked` and two `triaged`
- **WHEN** `find(type="capture", facet="status", limit=1)` is called
- **THEN** one row is returned and `facets` is `{field: "status", values: [{value: "new", count: 7}, {value: "parked", count: 3}, {value: "triaged", count: 2}]}`

#### Scenario: counts by kind

- **GIVEN** two calls and one decision that say "Fabrikam"
- **WHEN** `find(text="Fabrikam", facet="type")` is called
- **THEN** `facets.values` is `[{value: "call", count: 2}, {value: "decision", count: 1}]`

#### Scenario: an unknown facet is refused

- **WHEN** `find(type="capture", facet="mood")` is called
- **THEN** it fails `invalid_argument` with `details.argument == "facet"` and `details.allowed` including `status`

#### Scenario: a cut facet says so

- **GIVEN** twenty-two captures, each with its own `subtype`
- **WHEN** `find(type="capture", facet="subtype", limit=1)` is called
- **THEN** `facets.values` holds twenty values and `facets.truncated` is true

#### Scenario: a link facet value carries its title

- **GIVEN** two projects whose `origin` is person `12` "Robin Vale"
- **WHEN** `find(type="project", facet="origin")` is called
- **THEN** `facets.values` holds `{value: "person/12", count: 2, title: "Robin Vale"}`

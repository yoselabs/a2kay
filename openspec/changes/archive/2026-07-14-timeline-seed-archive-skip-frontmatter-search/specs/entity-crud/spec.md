# entity-crud

## ADDED Requirements

### Requirement: Companion templates render with the container's timestamps

When `entity.create` emits an `on_create_emit` companion (e.g. a project's `timeline`), the system
SHALL make the container's lifecycle timestamps (`created`, `updated`) available to the companion's
template render context, so a template placeholder such as `{{ created }}` resolves to the
container's creation time. The companion is composed at the same instant as its container, so its
`created` equals the container's `created`. This makes the dated timeline seed (per
bootstrap-ontology) land with a real date rather than an unresolved placeholder or empty stub.

#### Scenario: Project create produces a dated timeline

- **GIVEN** `project` type is registered with `on_create_emit=["timeline"]` and the `timeline`
  template seeds `- {{ created }} — Created.`
- **WHEN** `entity.create(type="project", id="137", slug="example", frontmatter={"title": "Example"})`
  is called
- **THEN** `Projects/137-example/timeline.md` exists with a `## Log` entry naming the project's
  `created` date
- **AND** the placeholder is fully resolved (no literal `{{ created }}` remains in the body)

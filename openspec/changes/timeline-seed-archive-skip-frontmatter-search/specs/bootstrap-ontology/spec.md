# bootstrap-ontology

## ADDED Requirements

### Requirement: Timeline template seeds a dated log entry

The shipped `timeline` template SHALL seed a **dated** first log entry from the timeline's
`created` timestamp, rather than a static undated stub. The template body SHALL render a log entry
of the form `- <created> — Created.` where `<created>` is substituted from the render context, so a
freshly created container's timeline records when it began instead of reading as empty scaffold.
The template remains a valid `timeline`-typed entity (frontmatter `type: timeline`, a `## Log`
section).

#### Scenario: A created timeline carries a dated entry

- **GIVEN** the `timeline` kind ships its template and a container is created at a known time
- **WHEN** the container's companion `timeline.md` is rendered from the template
- **THEN** its body contains a `## Log` section with a single entry naming the container's
  `created` date (not a bare `- Created.` stub)

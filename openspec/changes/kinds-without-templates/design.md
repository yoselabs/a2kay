## Context

Templates rendered through `services/files/compose.py`: the template's frontmatter merged
with the caller's fields, `{{ placeholder }}` rendering against the fields, the id and the
create stamp, and the template's body as the default body. `companion_types` emitted a
required single child only when that child kind shipped a template. Since
entity-is-fields-and-meta the server writes `type`, `id`, `created` and `updated` itself, and
since required-means-content a blank required field fails, so what remained of each template
was writing advice and a `status` starting value.

## Decisions

- **D1 — `guidance`, not `when_to_use`.** `when_to_use` is the one line `intro` lists for
  every kind and is held to the L0 token budget; the advice is a paragraph an agent reads
  when it is about to write that kind, so it goes on `describe` only.
- **D2 — defaults are not written.** ADR 0038: a field's `default` is what the graph records
  when the entity omits the field. A template wrote `status: Proposed` into the file; now the
  file stays as the caller wrote it and the graph answers `status: Proposed`. A caller that
  wants it in the file writes it.
- **D3 — no body is composed.** Placeholder rendering goes with the templates: nothing is
  left to render. `compose.py` is deleted; the store builds the document from the fields and
  the body the caller gave.
- **D4 — companions by composition alone.** `on_create_emit` (explicit) plus every child
  kind with cardinality `"1"`. Today that is `timeline` under project and research, which is
  what the template rule emitted.
- **D5 — `template` key is a replaced key.** Same treatment as `required_relations`: one
  meta-schema finding, ignored on load, no reader of it. The register verb refuses it,
  since it validates through the meta-schema.
- **D6 — `timeline` body optional.** It was `expected`, satisfied by the seeded log line;
  an empty new timeline would make every project create warn and the doctor exit 1.

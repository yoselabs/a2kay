## Why

Data reaches the vault without passing a2kay's write rules: hand edits on the repository, a
migration script, a git pull, a rule added after the data was written. `graph.validate_vault`
reports links and layout from the index; it does not run the rules a create or update applies
(required fields, field types, link format and target, body policy), and a file whose frontmatter
does not parse is skipped without a word. `ValidationService.validate_vault`, which runs those
rules over entities, has no caller. There is no one command that says whether the stored data
is valid (a2kay-bqc).

## What Changes

- New CLI verb `graph.doctor`, also reachable as `a2kay doctor`: the `validate_vault` report
  plus, for every indexable file read from disk, the findings `validate_entity` gives on a write,
  and a `frontmatter_parse` finding for each file that does not parse.
- `a2kay doctor` exits 1 when any finding is `warn` or `block`, or a link is broken; `info`
  findings (queues to triage) do not fail it.
- `graph.validate_vault` is unchanged: it stays a cheap index read on the agent surface.

## Capabilities

### Modified Capabilities

- `validation-service`: the doctor.

## Impact

CLI-only; the MCP surface is unchanged.

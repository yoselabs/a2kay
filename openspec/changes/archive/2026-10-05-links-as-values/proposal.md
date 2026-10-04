## Why

The consumer (an AI agent over MCP) should see entities, fields, links and types — not
markdown syntax. Today a link field value is a string the agent must author as `[[...]]`:
`link_format` refuses a bare value (`services/validation.py`), the graph indexer re-parses the
raw string (`graph_inline_index.py`, `graph_edge_rules.py`), and a name-only `[[Acme]]` in a field
silently unbinds when a namesake appears (ADR 0039). Display-name resync only touches bodies
(`link_names.py`), so field links keep stale names forever. Wikilink syntax is a storage detail
leaking into the contract.

## What Changes

- A link field value is a domain value `Link(ref, text)`: `ref` is the target's address or
  none (waiting), `text` is what was written. The file store renders it and parses it; nothing
  else sees `[[...]]` for fields.
- **BREAKING** Input: the agent writes a link field value as `type/id` or a name, not `[[...]]`.
  The write resolves it among the kinds the field accepts: one match binds now; several refuse
  the write with `ambiguous_ref` and the candidates; none stores it waiting, as written.
- On disk a bound link is `[[type/id|Title]]` (id-anchored, survives rename and move); a
  waiting link is `[[text]]`.
- **BREAKING** Read: a link field value is `{ref, title}`; `ref` null means waiting; `title` comes
  from the target's graph node, not from the file. Inline items (`statements[].evidence`, …) follow
  the same rule.
- **BREAKING** `link_format` no longer refuses a bare value; it refuses a value that cannot be read
  as a link. A `[[...]]` value is still accepted on input (old callers, old files).
- Validation and the graph indexer consume `Link`, never wikilink syntax.
- Display-name resync covers link fields and inline items, not only the body. It updates display
  text of anchored links only.
- A name-only field link is anchored only when a2kay writes its entity (create/update); a2kay
  never rewrites a file nobody is writing through it — no background pass, no rewrite of hand
  edits. The existing vault gets one supervised anchoring pass in the vault migration (bead
  a2kay-e2l), outside this change.
- Body mentions keep `[[...]]` as the agent-facing syntax. A write response lists body mentions
  that bind to nothing or to several entities.
- Old files with `[[Acme]]` or a bare `Acme` in a field still parse, index and read.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `id-links`: link field values as `Link`; write-time resolution; on-disk form; resync covers fields.
- `graph-index`: link-field edges are emitted from parsed `Link` values, not raw strings.
- `validation-service`: `link_format` and `link_target` judge a `Link`; a bare value is input, not an error.
- `entity-crud`: link field input and read shape; unresolved body mentions in the write response.

## Impact

- Code: `core` (new `Link` value), `services/files` (render/parse link fields), `services/validation.py`,
  `services/graph_inline_index.py`, `services/graph_edge_rules.py`, `services/graph_indexer.py`,
  `services/link_names.py`, the entity write path (resolution before validation), `wire/models.py`
  (write result gains unresolved mentions; read renders link values).
- Depends on `entity-is-fields-and-meta` (fields are a typed mapping, not frontmatter). Archives
  before `error-catalogue`: `ambiguous_ref` is emitted here as the current validation error
  with `details.reason = "ambiguous_ref"`; the catalogue keeps the name as its code, and names
  the wrong-kind refusal (finding `link_target`) `link_target_kind`.
- Wire envelope names (`frontmatter` vs `fields`, `type/id` vs `kay://`) stay as they are; `mcp-wire-v2`
  renames them. Only the value shape of link fields changes here.
- Graph: no schema bump; edge keys for anchored links are unchanged (`type/id`).
- Vault: no migration. Old field spellings keep working; resync rewrites stale display names in field links too.

## Order

Depends on `entity-is-fields-and-meta`; followed by `error-catalogue`. Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.

## Why

An agent's readiness review of the MCP server (`docs/research/mcp-feedback/00-verified-facts.md`)
found five defects that need no design decision:

- Six MCP tools (`entity_read/create/update/delete/move`, `graph_validate_vault`) had no
  docstring, so an agent saw only their names. The description is the verb's `__doc__`.
- Three descriptions named tools an agent cannot call: `ontology.describe` (CLI-only),
  `graph.backlinks` (spoke-only), and the dotted spelling `entity.read`, which is the audit name,
  not the MCP name.
- The graph indexer projected only `str/int/float/bool` frontmatter values into `node_prop`. YAML
  loads an unquoted `due: 2026-09-01` as a `date` and a timestamp as a `datetime`, so those fields
  were dropped and no `where` could find them. Booleans were stored as Python's `True`/`False`.
- A fixed-path kind (`Profile/me.md`) was advertised by `intro` at `Profile/me.md/`, a folder.
- `entity_read` listed one backlink per edge, so a child that is both contained in and mentions
  its parent appeared twice.

## What Changes

- Every MCP tool has a non-empty description, and no description names a tool by its dotted
  audit name. Two contract tests over `list_tools()` pin both.
- `node_prop` holds one text spelling per scalar: a bool as `true`/`false`, a date as
  `YYYY-MM-DD`, a UTC timestamp in the form a2kay writes `created`/`updated`, any other timestamp
  as ISO 8601. Declared defaults use the same spelling.
- A file pattern with no placeholder is its own location hint.
- `entity_read` lists each linked entity once in `backlinks` and `outgoing`, in edge order.

## Capabilities

### New Capabilities

### Modified Capabilities
- `mcp-surface`: every tool is described, and descriptions name only callable tools.
- `graph-index`: dates, timestamps and booleans are indexed with one spelling.
- `entity-crud`: `read` lists each linked entity once.
- `discovery-handshake`: a fixed-path kind's location is its file.

## Impact

- `routers/entity.py`, `routers/graph.py`, `routers/meta.py`, `routers/search.py` (docstrings,
  read dedupe); `services/graph_indexer.py` (`prop_text`); `core/vault_placement.py`
  (`directory_hint`).
- No wire shape changes. A vault indexed before this change re-spells its bool props on the next
  re-derive of each entity; a `where={"done": "True"}` caller must send `"true"`.

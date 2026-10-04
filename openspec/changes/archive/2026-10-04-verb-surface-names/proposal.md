## Why

`@read/@write/@list_(surfaces=...)` filtered the given names against `mcp, api, cli` and dropped
anything else without a word. A typo (`("mpc",)`) or a surface that does not exist yet (`("ui",)`)
produced a verb mounted on no surface at all: no error at import, no error at serve, the verb just
missing (bead a2kay-phx).

## What Changes

- An unknown surface name raises `ValueError` when the decorator runs, naming the bad name(s) and
  the allowed set.
- An empty `surfaces=()` raises too: it is the same outcome as a typo, a verb on no surface.
- Surface names are typed as a `Literal` (`Surface`), so the type checker flags a typo at the call
  site before the code runs.
- No new surface is added; a `ui` surface belongs to the web-UI design.

## Capabilities

### New Capabilities

### Modified Capabilities
- `mcp-surface`: a verb's surface list is checked when it is declared.

## Impact

- `routers/_base.py`; the `_CLI`/`_SPOKE` constants in `routers/{admin,entity,graph,meta,ontology}.py`.

## Why

mcp-feedback r4 §5: Haiku scored 22/30 against Opus's 28/30, and every miss was one trap. `find(text="P168")`
returned `project/166` labelled only `match: name`; Haiku read it as "no P168, the closest is 166". It also
read `project/160` as P160, a different entity. The server resolved the code correctly; the row did
not say how. Bead a2kay-p0h0.76.

## What Changes

- A `name` row found through an alias carries `alias`: that alias as the file spells it. A row found
  by its ref, id or title carries none.
- The intro route for old codes says a code is an alias, not an id.

## Impact

- Spec: vault-search, new requirement.
- Code: `services/graph_store.py` (`aliases_matching`), `services/retrieval.py`, `wire/models.py`,
  `services/discovery.py`.

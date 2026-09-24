## Why

a2kay carried four spellings of "an entity being validated", and none of them was the whole
thing:

| spelling | has | missing |
|---|---|---|
| `validate_entity(type_, frontmatter, body)` | all three, loose | no name, no uri |
| `EntityRef(uri, type, id, body)` | uri, type, body | **frontmatter** |
| `Document(frontmatter, body)` | frontmatter, body | **type** |
| `validate_vault(entities, refs)` | two parallel iterables | — because no shape carried both |

The cost showed up as a fake absence. `resolve_pending` was handed a whole `EntityRef` and
read only its `id` and `uri`, so its caller wrote `EntityRef(uri=uri, type="", id=...)` — an
empty string standing in for "unknown", which is exactly the absence spelling AGENTS.md §2
forbids. `validate_vault` needed two iterables over the same vault walk because nothing could
carry a uri *and* frontmatter at once.

Underneath, the design was already right: `entity.create` validates a frontmatter+body payload
straight off the MCP wire, before anything is written, and the gate reads a file into the same
shape. **Both paths already converge on one choke point** — the file is just one way to obtain
the payload. What was missing was a name for what converges.

## What Changes

- `Entity` replaces `EntityRef`: `type`, `frontmatter`, `body`, and an optional `uri`.
- `uri` is the one optional part, and honestly so: a create validates before it has an
  address. `validate_refs` requires one and says why — a broken-ref finding names its source.
- `Entity.from_document(type, doc)` is the file path's constructor. `Document` keeps carrying
  no type, because parsing markdown genuinely cannot tell you the type: only the path and the
  schemas can.
- `validate_entity(entity)` and `validate_refs(entity)` take the same unit.
- `validate_vault(entities)` takes **one** iterable and runs both passes over it.
- `resolve_pending(key, target_uri)` takes the two values it actually reads, which deletes the
  `type=""` at its only call site.

**Not** a pydantic model per entity type. a2kay's types are runtime data authored in a vault
`.yml`, so that would mean `create_model` per user type, rebuilt on every ontology edit, to
replace the JSON Schema already compiled and cached at `validation.py:444` for the same
answers. The severity/override/ratchet layer is unaffected either way — that is `a2kay-oeh`.

## Impact

- `EntityRef` is gone; `Entity` is exported in its place. Internal surface only — no verb
  signature changes, no wire change.
- `validate_vault`'s two-iterable form is gone. It had exactly one caller, a test.
- Spec touched: `validation-service`. Bead: `a2kay-3qg`.

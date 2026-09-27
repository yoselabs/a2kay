## Why

Architecture review candidate 5. Where a2kay's own config lives is answered in several
places: the validation baseline path in four (`app`, `precommit`, `admin`, a constant in
`validation`), the templates directory in three (`layout`, `ontology_store`, `compose`), the
constitution in two, and "skip `.a2kay/`" as a string literal in the watcher and the export.
`ValidationService` keeps its own copy of the kinds, kept in step by `register`/`deregister`
calls from the ontology router — a copy that anything else changing the ontology forgets.
And a hand-edited kind definition is ignored until `serve` restarts.

## What Changes

- `VaultLayout.validation_baseline`; every caller asks the layout.
- `OntologyStore.template_path` is the one template lookup (the vault's, else a core kind's
  packaged one); `OntologyStore.for_layout` builds the vault's store.
- The ontology router is given the constitution path.
- The watcher and the export judge a2kay's config through `vault_paths` / the layout.
- `ValidationService` reads the ontology store live; `register`/`deregister` are removed.
- `OntologyStore.load` swaps the loaded ontology in whole.
- The watcher reloads the ontology when a kind definition changes, and re-indexes.
- Dead: `ontology_dir_for`, `OntologyStore.for_instance`, `BASELINE_RELPATH`.

## Capabilities

### Modified Capabilities

- `validation-service`: validation reads the ontology live.
- `ontology-engine`: a hand-edited kind applies without restart.

## Impact

No wire change. `ValidationService(schemas=…)` accepts the store or a fixed mapping.

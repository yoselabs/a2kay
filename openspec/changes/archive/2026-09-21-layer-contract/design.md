## Context

This change is step 1 of 4. The whole sequence, the interfaces it builds toward, every
settled sub-decision with its reason, and the four known behaviour changes are recorded in
[`docs/design/entity-store-2026-09.md`](../../../docs/design/entity-store-2026-09.md). Read
that first; this file records only what is decided *here*.

## Decisions

### The allowlist is the mechanism, not a concession

The obvious way to restrict `frontmatter_io` is to migrate the callers first and add the
contract last. That fails in the ordinary way: the contract lands at the end of a long
refactor, so for the whole refactor nothing is enforcing anything, and the one module
everybody forgot is discovered by the contract failing on a Friday.

Inverting it makes the enforcement continuous. The contract lands first, kept from the first
commit because the allowlist names every current importer. Each later change deletes the
entries for the modules it migrates. A module that was supposed to be migrated and was not
still has its entry, and the entry says which change should have removed it.

### `a2kay.wire` is a layer, not a package inside `routers`

`routers/responses.py` imports `pydantic` and `typing` and nothing else. Three service
modules import it. Leaving it under `routers` means either six permanent `ignore_imports`
entries or a layers contract that does not say what it means.

Placing it *below* `services` rather than above is what lets a service name a verb's return
type without depending on verbs. It sits above `core` so a wire model can name a core type
later; nothing requires that yet.

### Two path functions move instead of one constructor argument

`core/layout.py:29` imports `services.ontology_store` for `default_config_root` and
`migrate_legacy_config`. Threading a config root into `VaultLayout` was the first idea and is
worse: `VaultLayout` already carries 26 public accessors and has 19 importers, and a new
required argument changes all 19 to fix an import in one. The two functions resolve
`$A2KAY_CONFIG_HOME` and move a directory — `ontology_store` was never their home.

### Three edges are named rather than fixed

- `services.jobs.ctx` → `routers.entity` / `graph` / `meta`, under `TYPE_CHECKING`
- `services.migration.writer` → `routers.entity`, under `TYPE_CHECKING`
- `services.jobs.runner` → `a2kay.jobsdk` → `a2kay.app`, the subprocess bridge already
  sanctioned by the spine-isolation contract

The first two are the same shape: a facade over the verbs, sitting one package below the
verbs it wraps. The honest fix is to move `services/jobs/ctx.py` above `routers`, which
touches the job-facing surface — and the whole point of this sequence is one argument at a
time. Filed, not done here.

## Risks

- **A 50-site import move can hide a behaviour change.** Mitigation: no file content changes
  in steps 1–3 beyond the module docstring and the import lines; `git log -p` on the move
  commit should read as a rename.
- **`EntitySummary` moving out of `routers/entity.py` touches the verb surface's declared
  return type.** `tests/test_mcp_surface_invariant.py` pins the wire shape and must stay
  green untouched — if it needs editing, something changed that should not have.

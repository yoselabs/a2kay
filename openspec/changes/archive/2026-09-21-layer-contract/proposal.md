## Why

a2kay has four layers and states none of them. `[tool.importlinter]` carries three
`forbidden` contracts — spine isolation, core↛routers, serve↛menubar — and no `layers`
contract, so the stack everyone works to is folklore. Run one and it breaks in nine
places:

| group | edges | what it is |
|---|---|---|
| `core` → `services` | 2 | `layout` reaches the ontology store for two path functions; `audit_middleware` reaches the audit store |
| `services` → `routers` | 6 | three of them are the wire models, which are pure pydantic and in the wrong package; three are a service holding a router |
| `services` → `app` | 1 | the jobsdk subprocess bridge, already sanctioned by the existing contract |

Six of the nine are a misplaced module, not a real dependency. `routers/responses.py` is
706 lines importing nothing but `pydantic` and `typing`, and `services/discovery.py`,
`services/sync.py` and `services/jobs/ctx.py` all reach up into the router package to get
at it. `core/layout.py` imports `services.ontology_store` for `default_config_root` and
`migrate_legacy_config` — two functions that read `$A2KAY_CONFIG_HOME` and move a directory,
and have nothing to do with the ontology.

The second half of this change matters more than the first. `core.frontmatter_io` is
importable from anywhere, and seventeen modules import it — six of them routers. That is
what makes the vault's markdown reach every layer, and it is what a repository over the file
has to stop. A store nobody is forced to go through is optional, and an optional store gets
bypassed. So this change adds a `forbidden` contract naming `frontmatter_io` and an
`ignore_imports` list holding **every module that imports it today**. The list is the
allowlist. Each later change in this sequence deletes entries from it, which means a module
that should have been migrated cannot be quietly skipped — removing its exemption is part of
the step that migrates it.

No behaviour changes. This is the scaffolding the next three changes hang off.

## What Changes

- **A `layers` contract**: `a2kay.app` > `a2kay.routers` > `a2kay.services` > `a2kay.wire` >
  `a2kay.core`.
- **`a2kay/wire/` is a new layer.** `routers/responses.py` moves to `a2kay/wire/models.py`,
  and `EntitySummary` moves there from `routers/entity.py:64` — it is a wire model declared
  in a verb module, which is why `jobs/ctx.py` imports a router to get it. Routers re-export
  nothing; call sites are updated.
- **`default_config_root`, `legacy_config_root` and `migrate_legacy_config` move** out of
  `services/ontology_store.py` into a new `core/config_home.py`. They resolve a config
  directory; the ontology store was never their home. `layout.py` and `ontology_store.py`
  both import them from `core` afterwards. Chosen over threading a config root through
  `VaultLayout`'s constructor: `layout.py` already has 26 public accessors and 19 importers,
  and a new required argument at 19 call sites buys less than moving two path functions.
- **`core/audit_middleware.py` moves to `services/audit_middleware.py`.** It constructs
  `AuditEntry` and writes to `AuditStore`; it is a service that happens to be spelled as a
  decorator. Routers may import it once it is in `services`.
- **Three edges stay, named and reasoned** in `ignore_imports` rather than silently allowed:
  `services.jobs.ctx` and `services.migration.writer` hold router *classes* under
  `TYPE_CHECKING`, and `services.jobs.runner` reaches `app` through the jobsdk bridge. The
  first two are a composition facade sitting one package too low; the bead for moving
  `services/jobs/ctx.py` above `routers` is filed and out of scope here.
- **The `frontmatter_io` allowlist**, as described above — initially wide, by construction.
- **Two false docstrings corrected.** `core/layout.py:16-18` and `:231` both state *"v0.1 is
  bring-your-own-git — we write these files but run no git commands"*. `services/sync.py:145-225`
  commits (`git add -A`, `git commit`), pulls (`--no-rebase --no-edit`), resolves merge
  stages and pushes with two retries. The default `A2KAY_SYNC_MODE` is `off`, which is
  presumably how the contradiction survived.

## Impact

- Import paths change for `responses` (→ `a2kay.wire.models`), `EntitySummary`,
  `audit_middleware` (→ `a2kay.services`), and the three config-home functions. Roughly 30
  production sites and 20 test sites. No verb signature changes, no wire change, no
  behaviour change.
- `make archlint` gains one `layers` contract and one `forbidden` contract.
- Specs touched: `layer-contract` (new). Beads: `a2kay-641.1`, under epic `a2kay-641`.

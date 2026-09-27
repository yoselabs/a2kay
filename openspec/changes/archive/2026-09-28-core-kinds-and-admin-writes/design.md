## Decisions

### D1 — Core kinds are packaged and merged at load

`src/a2kay/bootstrap/core/ontology/profile.yml` and `core/templates/profile.md` (moved from
the `k` pack). `CORE_KINDS = frozenset({"profile"})`. `OntologyStore.load` reads the vault
directory, then adds each packaged core kind the vault did not define. `delete` refuses a
core kind with `ValidationError(reason="core_kind")`. `install_bootstrap` copies core kinds
into the vault like any pack, so a vault stays self-describing to OKF readers; the load-time
merge is what holds for `pack="none"` and for a vault that deleted the file.

`compose.load_template` reads the vault template first and falls back to the packaged core
template, so a vault without `templates/profile.md` still gets the kernel's body.

### D2 — Jobs declare kinds

`JobMeta.kinds: tuple[str, ...]` (same total reader as `needs`). `missing_kinds(meta,
schemas)` is the one predicate. `Scheduler.tick` and `jobs_for_event` skip a job with missing
kinds; `run_job` raises `ValidationError(reason="job_kinds_missing")`; `admin.list_jobs` shows
`missing_kinds`; `graph.validate_vault` reports `job_kinds_missing` at `info` — it needs the
jobs directory, which `GraphRouter` receives from the layout.

Bundled: `adopt-inbox` → `dropped_file`; `intro-regen` → `note`; `profile-regen` → `note`;
`extract-shared-sources` → `source`. `project-attachment` declares none: it acts on whatever
entity has a projection, and its `artifact.*` triggers simply never fire without the kind.

The scheduler, the spawner and `run_job` take the vault's kinds as a callable or a
collection rather than the ontology store, so `services/jobs` still imports nothing from
the rest of `services`.

### D3 — The drop kind

`inbox_file` is renamed `dropped_file` in the kernel pack (`Drops/{slug}.md`, template
`dropped_file.md`). `core/inbox.py` is replaced by `services/files/dropped.py`, and no folder
is spelled anywhere: the unlinked drops are enumerated from the index
(`query_nodes(type=dropped_file, where={status: unlinked})`) and each is read through the file
storage for its triage fields. `adopt-inbox` asks the index whether a hash was adopted
(`graph.query(where={sha256})`), so it needs neither the folder nor a markdown parser and
leaves the markdown-owner allowlist. `INBOX_DIR` and `inbox_dir_path` are deleted. A vault
without the kind gets `[]` from every drop surface.

The nag now follows the index, so an out-of-band edit to a drop's `status` shows once the
watcher or a reconcile has reindexed it.
The finding stays `unlinked_inbox` and the intro section stays `inbox`: wire names, and the
drop folder is an inbox.

### D4 — Admin writes

`AdminRouter` takes the `EntityStore` and the event bus. `profile_set` is `store.save`
(or `store.create` when the kernel does not exist yet) inside `store.write()`, then publishes
`profile.updated`/`created`. `profile_get` is `store.get`. `resync_link_names` iterates
`iter_entities`, and for each whose body changes calls `store.save(ref, body=...)` in one
write scope, publishing `updated` per changed entity; indexable markdown that is no entity is
counted in `skipped_non_entity` and left alone.

They call the store, not `EntityRouter`: `@audited` has no nesting, so a nested
`entity.update` would log the profile body, which the audit-log spec forbids.

### D5 — One way to publish

`core.events.publish_change(bus, *, type_, id_, uri, op, instance, old_uri=None)` builds and
publishes the `ChangeEvent`, a no-op when the bus is `None`. `EntityRouter`, `AdminRouter`
(both the admin writes and `reconcile`'s divergence events) call it.

### D6 — The migration writer is a verb client

`services/migration/writer.py` → `cli/migration_writer.py`. The layer contract drops
`a2kay.services.migration.writer -> a2kay.routers.entity`.

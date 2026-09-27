## Context

`routers/admin.py` held 20 CLI verbs over seven domains. Most verbs were already a service
call plus a wire translation; five carried the implementation themselves.

## Decisions

- **D1 — each move goes to the module that already owns the domain.** Baseline seeding sits
  next to `write_baseline` and `block_checks` on `ValidationService`; the hook sits next to
  the sync gate it complements; the vault copy sits in the file storage package. Only the
  link-name resync gets a new module, because no existing one owns it.
- **D2 — the router keeps event publishing.** `resync_link_names` returns the refs it
  changed and the router publishes them, the same split `profile_set` and `reconcile` use:
  services never hold the change bus.
- **D3 — services return wire models when the shapes match.** A service-side copy of a wire
  model is deleted, not kept for symmetry. A service result that carries more than the wire
  needs (`Resync.changed`) stays its own type.

## Rejected

- **Moving the job-status and trust verbs into a jobs service.** Each is one store call;
  moving it adds a function and removes nothing.
- **A vault-health service shared by `graph.validate_vault` and the intro.** The intro reads
  the same sources but builds no findings; there is one assembler, so there is nothing to share.

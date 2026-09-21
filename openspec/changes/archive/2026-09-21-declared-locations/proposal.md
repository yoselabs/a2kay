## Why

`bootstrap/packs/k/ontology/profile.yml` has declared `file_pattern: Profile/me.md` from
the beginning. Seven code sites carried their own copy of that string anyway — the admin
profile verbs, the reconciler's orphan exemption, three places in discovery, and two
docstrings — so the declaration was decoration: editing it moved nothing. Two more sites
spelled `Inbox/files`, which the `inbox_file` kind likewise already declares.

This is what made the codebase read as coupled to markdown when the coupling was one
lookup away. `bootstrap/jobs/profile_regen.py` already proves the indirection works.

Separately, three rules about which files a2kay may touch were each stated in four or five
places and enforced in none:

- a **derived** sibling (`*.distilled.md`) must be indexer-skipped, **event-free** so a
  regen job cannot re-fire on its own output, and never synced;
- a2kay's own **config** tree is never vault content;
- a top-level `Archive/` is **retained but excluded** from every derived index.

`graph_indexer`, `reconciler`, `watcher`, `migration/provenance` and the write side each
answered those their own way. The event-free half is the one that kept getting lost,
because a per-call-site skip is written where someone was already skipping.

## What Changes

- **`core/vault_paths.py`** states the three rules once: `is_derived`, `is_config`,
  `is_archived`, the `is_indexable` walk predicate they compose into, and
  `derived_sibling`. They are kept apart rather than collapsed into one "skip", because a
  derived file is a2kay's output and an archived file is the user's, deliberately parked.
  Everything takes a name and touches no filesystem, so the rules are testable without a
  vault and cannot be made to disagree by what happens to exist on disk.
- **`declared_path(schemas, type_, id_)`** resolves an entity's location from its own
  `file_pattern`, with `profile_kernel_path` and `inbox_dir_path` over it. Every hardcoded
  site now asks.
- **The fallback exists and is single.** A `kernel`-pack vault has an identity kernel and
  no `profile` kind — a real state, not an error — so `PROFILE_KERNEL_FALLBACK` is the one
  place that spelling lives, with `core.inbox.INBOX_DIR` its counterpart.
- **A test greps for it.** Any module outside those two that puts `Profile/me.md` or
  `Inbox/files` in a string literal fails. Docstrings are excluded deliberately: naming
  the path while explaining what a `file_pattern` is, is prose doing its job.

## Impact

- No verb signature changes and no wire change. `discovery.user_section` and
  `discovery.profile_suggestion` take the schemas they now consult.
- `UserSection.source` reports the resolved filename rather than a hardcoded one, so it
  follows the ontology if the kernel moves.
- `admin.profile_set` now creates the kernel's parent directory, which it previously
  assumed existed.
- Subsumes `a2kay-pwr` — the five independent answers to "is this path machine-written?"
- Specs touched: `vault-layout`. Bead: `a2kay-641.4`.

## Context

`app.build_components` is the one way any process opens a vault: `serve`, the verb CLI,
`migrate` and the job SDK all call it. Its first four lines scaffold the folder
(`scaffold_config`, `ensure_git_files`, `ensure_derived`, `install_bootstrap`), so opening
and creating are the same step. Since server-owned-history, `ensure_git_files` also rewrites
the managed region of an existing `.gitignore`, which is how running `a2kay admin --help` in
the a2kay repository edited that repository's `.gitignore`.

Verbs carry a `VerbMarker` with `kind` read, write or list (`routers/_base.py`), stamped on
the `@audited` wrapper. Nothing reads `kind` at call time. Every vault write already runs in
the write scope (`core/write_scope.py`), and every verb call already has a `Call` in the
call context (`core/call_context.py`), set by `@audited` before the verb body runs.

## Goals / Non-Goals

**Goals:** a folder becomes a vault only through `a2kay init`; every command that opens a
vault refuses a folder that is not one and writes nothing there; a read verb cannot change
the vault.

**Non-Goals:** creating or linking a git repository or a remote at init, cloning a vault,
and Docker's first start — all bead a2kay-fef. Keeping derived caches unchanged on reads.

## Decisions

- **D1 — a vault is a folder with `.a2kay/pack.yml`.** Init writes it last; it is committed,
  so a clone has it and opens without init. `.a2kay/` alone is not enough: a crashed or
  partial scaffold leaves the folder without a pack.
- **D2 — `init_vault(instance, vault_root, config_root, pack)` holds the scaffolding;
  `build_components` refuses with `NotAVaultError` (kind `input`) before touching anything.**
  One opener, one creator. The error names the folder and says to run `a2kay init` there.
- **D3 — init is idempotent and is the only thing that refreshes managed files.** On a vault
  it creates what is missing, rewrites only the managed `.gitignore` region, and never
  re-selects the pack (the existing installer rules). Serve no longer refreshes the region on
  start: startup writes nothing into the vault. A release that changes the region says to
  re-run `a2kay init`.
- **D4 — the read check sits in the write scope.** `@audited` reads the verb's marker when
  the call starts and records `read_only` on the `Call`; entering the write scope while the
  current call is read-only raises `ReadVerbWroteError` (kind `bug`) before any file is
  written. A write verb calling a read verb in-process keeps the outer call, so it may
  write; a read verb calling a write verb in-process fails, which is the point. `list` counts
  as read. The marker attribute moves to `core` so `services` can read it without importing
  `routers`.
- **D5 — "never changes anything" means the vault.** Derived state outside the vault — the
  DuckDB indexes, the conversion cache, the token file — is rebuildable cache. Opening a
  vault still catches the index up with files changed while it was closed, and a first
  search may build its index. None of that is in history or visible to the owner. Confirmed by the
  owner 2026-09-30.
- **D6 — commands that open no vault are unchanged:** `token`, `snippet`, `status`,
  `owner-login-item`. `--help` of the verb CLI needs the routers, so outside a vault it
  refuses like any verb.
- **D7 — init runs no git command** (the `vault-layout` rule for bootstrap files). It
  prints a line when the folder is not a git repository, since history needs one.

## Risks / Trade-offs

- [Docker's empty volume no longer serves] → the image's `serve` refuses until
  `docker run … a2kay init` has run once; documented. a2kay-fef decides whether the image
  inits or clones by itself.
- [Tests build components on bare temp folders everywhere] → a test helper initializes
  first; the refusal gets its own tests.
- [An upgrade that changes the managed region goes unnoticed] → the region only changes
  with a release; the release notes say to re-run init. The history status still lists any
  file the old region failed to ignore.

## Migration Plan

1. The owner's new vault (`~/Workspaces/a2kay-vault`) already has `.a2kay/pack.yml`, so it
   opens unchanged. The old knowledge base at `~/Documents/Knowledge` is only a migration
   source and is never initialized; at cutover (bead a2kay-4v1) a clone of the new vault
   takes its place, and a clone needs no init.
2. Docker deployments: run `a2kay init` once in the vault volume (or mount a clone).

# On-serve filesystem watcher for out-of-band edits

## Why

a2kay's change bus fires on a2kay's **own** verb writes. An out-of-band edit —
Obsidian, `git pull`, any external process — never calls a verb, so nothing
fires: the graph/search index goes stale and no reactive job runs until someone
manually runs `admin reconcile`. `reactive-reconcile` already wired
`reconcile → bus → triggers`; what was missing was an **automatic driver**.
`deploy.md` and a code comment both called the watcher a "planned follow-up."

The honest reason it wasn't event-driven already: the *event* for an out-of-band
edit is an OS filesystem event, which needs a watcher to receive — a2kay's bus
can't see edits that bypass its verbs. This adds that watcher, so out-of-band
edits become event-driven like everything else.

## What Changes

- Add `watchfiles` (async-native FS events — inotify/FSEvents — with built-in
  debounce/coalescing; a far cleaner fit for an async on-serve service than a
  thread-based watcher).
- New `services/watcher.py`: `make_fs_watcher_service(components)` — an on-serve
  service (a2kit ADR-0030 `serve_services`) that watches the vault for `.md`
  changes (skipping `.a2kay/` internals + `*.distilled.md`), and per debounced
  burst runs the existing in-process `admin.reconcile` → index refresh +
  `ChangeEvent`s → reactive triggers.
- Register it in `app.py` alongside the job-trigger service (now **two**
  serve_services).
- The watcher runs on **every** `serve` — freshness is index-only and needs no
  spoke; reactive jobs off those edits still fire only when `--internal-uds` bound
  the spoke (via the job-trigger service). a2kay's own writes are seen too but are
  harmless: `reconcile` is content-hash based, so an already-indexed file shows no
  divergence → no event, no double-fire (worst case a coalesced redundant scan).
- Flip the "planned follow-up" notes in `deploy.md` and `entity.py`.

## Non-goals

- **Scoped reconcile** (only the changed paths). v1 runs a full-vault reconcile per
  debounced burst — idempotent and cheap at personal-vault scale. Scoping it to the
  paths `watchfiles` reports is a later optimization (backlog).
- **Ignoring a2kay's own writes explicitly.** Not needed — content-hash reconcile
  makes them no-op divergences. A self-write suppression set is only worth it if
  the redundant-scan cost ever bites.

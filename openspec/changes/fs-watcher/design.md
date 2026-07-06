# Design

## The watcher is just the automatic driver of reconcile

`reactive-reconcile` already proved `reconcile → bus → triggers` works in-process
under serve (`test_reactive_reconcile_e2e` calls `admin.reconcile()` by hand). The
watcher changes *nothing* about that path — it only calls the same
`components.admin_router.reconcile()` automatically, on a debounced burst of FS
events, instead of on a manual invocation. So the whole reconcile/bus/trigger
machinery is reused untouched; this change is the missing input edge.

## watchfiles over watchdog

For an **async** on-serve service, `watchfiles.awatch` is the right tool: it is an
async generator (`async for changes in awatch(...)`), debounces/coalesces bursts
internally, filters via `watch_filter`, and cancels cleanly via `stop_event` +
task cancellation. `watchdog` is thread-based and would need manual
loop-marshaling (`call_soon_threadsafe`) and a hand-rolled debounce. Same
event-driven behavior, far less glue. `watchfiles` is small and widely used.

## Runs on every serve, not spoke-gated

The scheduler is inert without `--internal-uds` because it needs the spoke to
*spawn jobs*. The watcher needs no spoke — `reconcile` updates the index
in-process. Freshness is valuable on every serve, so the watcher always runs.
Reactive jobs *off* those detected edits still require the spoke (the job-trigger
service subscribes to the bus); with no spoke, the watcher keeps the index fresh
and simply fires no jobs. Clean separation: watcher = freshness; scheduler = jobs.

## Self-writes don't double-fire (no bookkeeping needed)

The watcher sees a2kay's own writes too (they touch `.md` under the vault). Left
naive, that could re-fire reactive triggers. It doesn't, for free: `reconcile` is
content-hash based, and a2kay's write path already indexed the file with its new
hash, so the watcher-triggered reconcile finds **no divergence** → publishes
nothing → no double-fire. The only cost is a redundant scan, which the debounce
coalesces. So no "paths a2kay just wrote" suppression set is needed in v1.

## Filter

`_is_entity_md` keeps only entity markdown: path ends `.md`, is not
`*.distilled.md` (indexer-skipped overlays), and is not under `.a2kay/`
(ontology/jobs/config, not entities). watchfiles' `DefaultFilter` already drops
`.git`, `__pycache__`, editor temp/swap files, so bursty atomic-save churn is
pre-filtered. The derived DBs live outside the vault root, so DB writes never
reach the watcher.

## No feedback loop

`reconcile` never writes `.md` files (it re-indexes the graph DB, which is outside
the vault root), so a watcher-triggered reconcile produces no new FS event under
the vault → it terminates. Distilled overlays a job might write are filtered out
and indexer-skipped regardless.

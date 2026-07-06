# Design

## The enablement mechanism (and why it's Docker-CMD, not code)

a2kit's `internal_uds` is a **serve-invocation parameter only**: CLI `--internal-uds`
→ `serve_process(internal_uds=…)` → `ServeContext(internal_uds=…)`. There is no
app/runtime field a2kit reads as a default (verified in a2kit 0.49.2 serve.py /
_serve.py). a2kay does not own the `serve` command (`__main__.py` → `a2kit.run`),
so the only a2kay-side lever on the shipped default is the **Dockerfile CMD**.

That is exactly what the Dockerfile always intended — line 12: *"CMD to opt in once
a runner exists."* This change makes good on that TODO. The clean, general fix
(so a bare local `a2kay serve` also runs jobs) needs an a2kit affordance — an app
declaring that its `serve_services` require the spoke — and is logged as a Track-3
follow-up, not built here.

**Socket path.** `--internal-uds /tmp/a2kay-spoke.sock`. `/tmp` is always writable
and container-local (a bind-mounted VOLUME could be a network fs where AF_UNIX
fails), and a socket there is outside the vault so it is never indexed. Exec-form
CMD stays (no shell), so no runtime `mkdir` is needed.

## Safety: enabling the scheduler cannot execute untrusted code

The spoke and the trust gate are **independent**. Enabling the spoke lets the
scheduler *dispatch*; whether a job *executes* is decided separately by
`resolve_trusted_record` (`runner.py`), shared by `run_job` and the in-serve
`JobSpawner`, which raises `TrustRequiredError` before minting a lease or spawning
when `TrustStore.is_trusted` is false. `is_trusted` is true only when an explicit
grant exists AND `jobs_hash(jobs_dir)` matches the recorded hash — so a fresh
vault, or one whose jobs changed since the grant, executes nothing. Turning the
scheduler on by default therefore changes *when the loop runs*, not *what may
execute*. The untrusted-vault test variant pins this.

## Proving the real wiring without subprocess-serve flakiness

`make check` must stay green whole-tree, so a full `a2kay serve` subprocess (port
binding, readiness races, teardown) is the wrong tool. Instead the test runs the
**exact production service function** — `runtime.serve_services[0]`, i.e. the
`make_job_trigger_service(c)` closure the shipped `serve` invokes — as a cancelable
task, passing a **real a2kit `ServeContext(internal_uds=…)`** (not the
`_ServeContext` stand-in the existing e2es use). This closes the one unproven link:
that the registered on-serve service, given a real serve context with a spoke,
actually starts the scheduler and fires a job. The spoke harness (uvicorn on a
short-named AF_UNIX socket + a real subprocess job spawn) is the same pattern the
existing scheduler/projection e2es already run reliably in `make check`.

**Reactive, not scheduled, to stay fast + deterministic.** `run_forever`'s poll
tick is 30 s; waiting on it would be slow and flaky. The registered service also
subscribes `scheduler.on_change` to the change bus, so the test triggers a job by
doing a real `entity.create` (which publishes a post-commit `ChangeEvent`) and a
job whose `triggers: ["project.created"]` matches — the job fires immediately, no
polling on wall-clock. The job's `ctx.update` sets an observable marker on the same
entity; the test polls the entity read (bounded) for the marker, then cancels the
service task (its `finally` unsubscribes + drains + closes history).

The job triggers on `project.created` and writes `project.updated`, which is not a
trigger — no self-retrigger loop.

## Spec placement

`job-scheduler` owns "serve runs a scheduler only when an internal spoke is
present" (unchanged — still true). The new guarantee — *the default served
deployment runs the runtime, execution gated by trust* — is added there as a
sibling requirement, with a reactive-fires-under-trust scenario and an
untrusted-runs-nothing scenario. The trust mechanism itself is already speced in
`vault-trust`; the new scenarios connect it to the scheduler path.

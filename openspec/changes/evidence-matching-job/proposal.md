## Why

`statement` is a core kind only because engine code names it: the evidence matcher, a proposals
table, a dismiss verb, an `intro` section and a doctor finding (ADR 0037: what the engine names, it
ships). ADR 0038 left this as a stopgap until a job could reach search and keep a queue (a2kay-dhl).
`job-reads` gives jobs set reads and search; `asks` gives every asker one queue the owner answers;
`update-merges-items` lets an answer touch one statement. With those, matching is pack code, and
`statement` can live in the kernel pack beside the kinds that hold it.

## What Changes

- **A kernel-pack job `match-evidence`** does what the matcher service does: on a document's create
  or update (triggers on the kinds that carry `strength` or attachments) and on a schedule, it finds
  open statements the document may back (graph-local first, then lexical search over statements),
  ranks and caps them, and creates one **ask** per pair: "<document> may back '<claim>'", options
  `accept` / `reject`.
- **The answer is applied by the job** with a keyed update: `accept` appends the document to the
  statement's `evidence`, `reject` to its `rejected_evidence`; then the ask is deleted. A pair
  already in either list, or already asked, is not asked again.
- **Removed from the engine:** the matcher service, the `evidence_proposal` table (graph schema),
  `admin.list_evidence_proposals` / `dismiss_evidence_proposal`, the `intro` `verification` section,
  the `pending_evidence` finding, `evidence_dismissal`.
- **`statement` moves from core to the kernel pack.** Core keeps `profile`, `dropped_file`, `ask`.
  The vault's pack copies are refreshed so installed vaults keep reifying statements.
- **Reactive runs are coalesced:** the scheduler runs a job once per entity per burst of events, so
  a bulk import does not spawn a process per write.
- Matching needs a trusted vault, like every job.

## Capabilities

### Modified Capabilities

- `evidence-verification`: matching is a pack job; proposals are asks.
- `ontology-engine`: `statement` is a kernel-pack kind.
- `job-scheduler`: reactive triggers coalesce.

## Impact

Depends on `job-reads`, `update-merges-items`, `asks`. Run the job beside the service on kay-vault
and compare what each would ask before deleting the service.

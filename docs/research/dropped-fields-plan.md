# Fields the migration dropped: which to declare

Status: owner decided 2026-10-08 (bead a2kay-p0h0.77), see §Decision. Source: mcp-feedback r4 §3.2, §4; counts from the
K vault frontmatter (non-empty values), 2026-10-08.

The migration kept a K key only when the vault kind declared a field for it; the rest went nowhere
(`extra` holds only `k_source`, `source_hash`, `k_claim`). The migration code is deleted, so a restore is
a one-off script: read the K file named by `extra.k_source`, write the value through a2kay.

Rule used below: declare a field only when an agent asks a question that filters, sorts or counts by it.
A value that is only read belongs in the body.

## Declare (✅)

| kind | field | K count | question it answers | shape |
|---|---|---|---|---|
| call | `organiser` | 341 (inside `events`) | who organised the calls with X | `link[person]`; a name with no person stays text |
| call | `event_title` | 341 | which calls were the "quarterly planning" meeting | string |
| call | `participants` from `events.attendees` | 341 | who attended | existing field; check how many vault calls have it before restoring |
| claim | `confidence` | 218 of 220 (P160) + 25 (R189, now in `extra.k_claim`) | which claims are low-confidence | enum `high/medium/low` |
| signal | `origin` | 688 | which signals are vendor claims vs fleet experience | enum of K's values (fleet, research, industry, vendor, Alex…) |
| signal | `strength` values `vendor-claim`, `anecdote` | 52 collapsed into `asserted` | "a vendor's blog is never measured" | add enum values, re-mark 52 |
| decision | `decided_by` | 67 | which decisions the owner has not ratified | enum `owner/session` |
| probe | `due` | 1 (+ dates in bodies) | what is due next | date, `order="due"` |
| probe | `settles` as a list | 11 | which questions a probe settles | `list[link[question]]` |

## Body, not a field (❌ as a field)

| kind | K key | why |
|---|---|---|
| call | `action_items` (342) | read, never filtered; a `## Action items` section |
| call | session offset (3) | locates a call in a shared recording; one line in the body |
| call | `enricher`, `enriched_at`, `mentions` | provenance of a K job that no longer runs |
| signal | `via` (257), `experienced_on` (35) | read with the sources; a line in `## Sources` |
| claim | `born` | the same date as `created`; fix `created` instead |
| probe | `owner`, `opened`, `cost` | always the owner or a session; `created`; read only |
| question | `raised_by`, `raised` | `created` |
| person | `title`, `role` | the `employment` kind holds them |
| project, research | `updated`, `decay_score`, `relevance_score` | server-owned or a dead K ranking |

## Not decided here

- `mechanism.addresses` became `option.evidence → claim`: the same edge with the opposite meaning (an
  option addresses a hypothesis; evidence supports it). A separate fix.
- Cluster artifacts sitting in `claim.evidence` (r4 §3.6): a data cleanup, not a field.

## Decision (owner, 2026-10-08)

| field | decision |
|---|---|
| call `organiser`, `event_title` | ✅ declare |
| call attendees | ✅ into the existing `participants` (`list[string]`): raw names from the event, one field, no links. `people`/`companies` links stay as they are |
| claim `confidence` | ✅ declare |
| decision `decided_by` | ✅ declare |
| signal `strength` values `vendor-claim`, `anecdote` | ❌ no new enum values; the K value goes into the body as plain text |
| probe `due` | ❌ not now (one value in K) |
| probe `settles` | ✅ as a relation: a list of links, not a custom field |
| everything else | migrate as is where a field exists; the ontology gets reorganised later, values reabsorbed then |

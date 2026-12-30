# Preventing and settling write conflicts between several machines

Switching it on, checking it and going back: [record-sync-switch.md](record-sync-switch.md).

A strategy for a system where several machines write the same records, synchronise through one shared place, and run
background jobs, some of which cost money (model calls). It is written to be reused in another project. The first
project's own design was in a companion note, two-job-runners.md, which is not in this repository.

**State: a design. None of it is built.** The git mechanics were tried in throwaway local repositories, not against
a hosted service. Section 11 says what was and was not tried.

## 1. Priorities it was designed for

| priority | consequence |
|---|---|
| Consistency is not given up | No record may end up in a state nobody wrote and that breaks its own rules |
| Paid work is not bought twice | Paid work is reserved before it starts, and its result is kept |
| Delay may be given up | Paid work may wait for the shared place to be reachable |
| A machine without network keeps working | Edits and free work never require a lock |
| Job authors never handle locks | The job runner does it |

With other priorities the answers below change. Restate them for the new project first.

## 2. Vocabulary

| term | meaning |
|---|---|
| Sync point | The one place every machine publishes to (a git remote here) |
| Record | The unit that is locked and merged (a file with fields and a body here) |
| Version | A hash of a record's content. It means the same on every machine |
| Hold | A lock on one record, kept at the sync point, outside the history of the data |
| Person's write | A write by a human or by an agent acting for them, including a hand edit of a file |
| Free job, paid job | A job that costs only compute, and one that calls a paid model |
| Clash | Two sides changed the same field to different values, or their merge breaks a record's rules |

## 3. The whole strategy in one table

Split writers by one question: **does it spend before it writes?** A job does: refusing it at the write comes after
the money or work is gone, so it must be told "not yours" before it starts. A person's write spends nothing: a
refusal or a later correction costs little.

| writer | before writing | after a clash |
|---|---|---|
| Free job | a hold, when the sync point is reachable; none offline | its whole change is dropped; it redoes the record |
| Paid job | a hold, always; without the sync point it does not start | the kept answer is applied to the record as it is now; nothing is bought again |
| Person or agent | no lock; the record's version is checked on this machine | field by field, newest wins |
| Hand edit | nothing is possible: the file is already changed | field by field, newest wins |

## 4. Prevention

### 4.1 Version check on every write (optimistic)

- The writer sends the version it read. A write against an older version is refused, with the current record.
- This spans any read-then-write gap, so it needs no lock and leaves nothing to clean up.
- Adding or removing a member of a set needs no version: it cannot conflict.
- It only checks the local copy. Across machines it is the sync, not this check, that finds a clash (section 5).

### 4.2 Holds for jobs (pessimistic)

A hold in git is one ref outside the branches, `refs/<app>/holds/<kind>/<id>`, pointing at a commit with no parent
and no files. The commit message says which machine holds it, for which job and run, whether the work is paid, and
for how long a free hold stays good. No file, no folder, no commit on the data branch. An ordinary fetch does not
bring these refs.

| action | git operation |
|---|---|
| take, only if nobody has it | `git push --force-with-lease=<ref>: origin <commit>:<ref>` |
| list | `git ls-remote origin "refs/<app>/*"` |
| release, only if still mine | a push that deletes the ref, leased on my commit |
| take over a dead one | a push leased on the exact value that was watched going stale |

The sync point compares and writes in one step, so of two machines asking at once exactly one wins.

For each batch, the job runner (not the job):

1. Lists the holds and picks pending records that nobody holds.
2. Takes them in one push; each is answered "taken" or "refused".
3. **Fetches, merges and re-reads.** A hold says nobody is on the record now, not that nobody already did it.
4. Runs the job on exactly those records.
5. Publishes the results and releases the holds in one all-or-nothing push.

Rules:

- A free hold expires: the job's timeout plus a margin, measured on the watching machine's own clock from when it
  first saw the hold unchanged. Two machines' clocks are never compared here.
- **A paid hold never passes by itself.** A silent holder may have paid already. It ends when the work is published,
  when the holder shows no paid call was made, or when the owner releases it.
- The paid model is reachable only from a run that holds its records. No job can opt out.
- A job that creates records names them from its input, never from a counter, or it needs a hold too.
- A machine starts only jobs it can run (it has the model, the input folder, the config), and can be told to run
  none.

### 4.3 What gets no lock, and why

| refused | why |
|---|---|
| Lock before a person's or agent's write | A hand edit cannot ask first; offline it blocks or protects nothing; an agent that reads and walks away leaves it held |
| Lock on read | Every read would call the sync point and fail offline; a stale read is already caught by the version |

## 5. Publishing a person's write

1. Write and commit locally. Answer "saved" at once.
2. Push right behind it. Edits made close together share a push; one call with many items is one commit.
3. Refused because another machine published first: fetch, merge by section 6, push again.
4. Where the merge dropped something the caller wrote, tell them on their next call, or file a question if there is
   none.

The price: "saved" can later turn out to have lost. The stricter alternative waits for the push before answering
and refuses the write at once; it costs a network round trip on every write, more for an agent making many small
ones. Choose it where a caller acts irreversibly on "saved".

## 6. Settling clashes at sync

Merge each record against the last state both sides shared, outside the working tree, and change nothing until the
result is whole. Changes that do not overlap both stand, except for duplicate results from the same job below.

### 6.1 Person against person: field by field, newest wins

- Only one side changed a field: that change stands.
- Both changed it: **the newest write's value stands.** The older one stays in history. No question is asked.
- The long text body is one field. No merging inside it.
- A set field merges by member and never clashes.
- Creation time takes the earlier value, update time the later.
- **Check the merged record against its kind's rules.** If it breaks one (status "done" without the outcome that
  "done" requires), take the newest side's whole change and file a question holding the other.
- "Newest" trusts both machines' clocks. A wrong clock picks the wrong value, silently. On a tie, the already
  published value stands.

### 6.2 Anything involving a job: one side's whole change

A job writes fields that belong together (status, text, links). Picking winners per field can produce "text
written" on a record with no text: a record nobody wrote. So where either side is a job and they clash, one side's
whole change to the record stands:

- **The same job changed the same record on both sides:** the published result stands and the late job result is
  dropped whole, including fields that do not overlap. Job identity is the name in `A2kay-Principal: job:<name>`,
  not the run id. If the late history also contains a person's edit, keep that edit through field merge or offer
  the late record in a question; never silently discard it.
- **Different jobs changed different fields:** both changes stand.
- **Different jobs clash on a field:** the published whole record stands. Drop the late result and mark its run
  for redo, whether free or paid; it runs again only if there is still work. A person on either side still gets
  the protections in the table below.
- **Both sides created the same new record:** combine one-sided fields and body sections, even for the same job
  name. A text containing the other text keeps the fuller version. Clashing fields or sections keep the published
  value. Job-only clashes never ask; a clash involving a person asks with the complete other record. This never
  locks. If the combination breaks kind rules, take the newest whole side; preserve lost person content in a
  question and let jobs rerun for lost job content. New plain files keep published content and ask only when the
  dropped side includes person content.

For clashes involving a person, use this table:

| the late side is | the published side is | stands | the other |
|---|---|---|---|
| free job | anything | published | dropped; the record is pending again |
| person | free job | the person's | dropped; the job redoes it |
| paid job | anything | published | answer kept on disk, applied to the published record, no new call |
| person | paid job | the paid job's | kept in history; a question offers to apply it |

A job's dropped change takes with it the questions and follow-up records that same run created, so a redo does not
duplicate them.

Write-time provenance records `A2kay-Job-Paid: yes|no`. A job without `needs: [llm]` is free. Otherwise the job's
`llm_provider` overrides the machine registry's `llm.provider`, then the provider default applies. As in the claim
gate, `openai-compatible` is treated as local/free; other providers are treated as paid. Attempt budgets and run
bounds restrict calls, but do not change this capability classification. A missing or invalid trailer is paid.

The history reader `derive_side` currently compares neighbouring record snapshots. Its input must be a linear
parent-to-child history: a topologically ordered list containing merge commits can misattribute a sibling's
changes to the next commit. It does not yet derive changes against each commit's actual parent.

### 6.3 Other cases

| case | rule |
|---|---|
| Delete against edit | a delete is a change to every field, judged by the tables above |
| One operation writing several records (merge two, split, move) | stands or falls as one. **Open:** commits must record which writes were one operation |
| The same content created on both sides | not a clash |
| New records at the same path | combine one-sided content; published wins clashes; ask only for person clashes |
| Binary file with two contents | published side, plus a question |
| Schema or configuration file | stop and ask the owner; this is the one case that still locks everything |

For a clashing plain file, an unknown record writer, non-text record contents, links to a deleted
record, inconsistent attachment contents, a person's edits to a dropped job's new record, or a move
or renumbering that cannot be resolved safely, keep the published version and ask about the complete
other version. The question names what clashed in plain words and holds all affected record and
attachment bytes, including deletions. Both versions of an attachment are retained. Other records
continue syncing. Any other record-planning failure follows the same rule. The exceptions that may
still lock are settings or ontology changed on both sides. New records and plain files at the same
path never lock. A merged record that breaks its kind's rules still takes the newest whole side
and asks about the other, as in section 6.1.

File placement follows record identity, not its previous path. A move on one side and an edit on the other keep
both at the moved path. Competing moves keep the published path and file a question holding the late path and
record bytes. A container carries its children; a leaf carries its attachment directory. Align these owned paths
before merging their contents, reject overwrites, and check the final inventory for duplicate identities before
committing. Sync must never report success with two files carrying one identity.

File mode is merged independently of content: unchanged modes survive rewritten content, and a one-sided mode
change stands. Competing modes take the published mode without an owner lock; a question preserves a lost
person's change, including its original mode and bytes (or submodule commit id). Unchanged symlinks and submodules
remain tree entries, never record content. The installed git-porcelain `commit_merge` accepts only byte/deletion
resolutions and infers their modes from its merge tree; it cannot directly accept a mode or a submodule resolution.
The adapter therefore prepares the selected modes and non-blob entries in a temporary index tree first, then uses
`commit_merge` and `advance_merge` to retain those modes in the committed tree and checkout.

Never leave the whole store locked over one record.

### 6.4 Identity, which merging does not fix

- Name every machine and stamp the name on every commit.
- A failure report's identity includes the machine, so one machine's success does not delete the other's failure.
- Sequential ids collide across machines. Before merging, renumber the unpublished side and rewrite its links, or
  use ids that cannot collide.

## 7. Never lose a paid result

- Write every model answer to local disk, keyed by its input, before the job sees it.
- If the write is refused because the record changed meanwhile, apply the kept answer to the record as it is now.
- Reserve an attempt durably before calling the provider, with a daily limit.

This is worth building even with one machine: a record edited while the model answers loses the answer.

Still able to pay twice: an answer lost on the network; the holder's disk dying; the owner releasing a paid hold
whose machine is away; the input having changed; a sync point that cannot arbitrate.

## 8. What can serve as the sync point

It must say yes to exactly one of two askers.

| sync point | can arbitrate |
|---|---|
| Hosted git service or private git server | yes |
| Bare repository on a disk all machines mount | very likely; tried on a local disk only |
| Repository in an iCloud or Dropbox folder | **no**: each machine succeeds against its own copy. Use for one writing machine only |

Keep the lock store replaceable: take a batch if absent, list, release if mine, take over if unchanged. The data
store needs one thing: publish only if nobody published since the state I saw.

## 9. Refused approaches

| approach | why |
|---|---|
| Majority-vote consensus (Raft) | With two machines, one being off stops everything |
| CRDT libraries | Only the idea of merging by field is used; records stay plain files people can edit |
| Claims in a local tracker database | Atomic on one machine only |
| One lock for "who runs jobs" | No parallel work across machines |
| Squashing published commits | The other machine's merge brings them back |
| Field by field for jobs | Produces records nobody wrote |
| Setting a clashing record aside until the owner decides | A frozen state everything must respect, and the owner becomes the merge tool |

## 10. Build order

Each step is useful alone.

1. A switch that lets a machine run no jobs. Ends job-against-job clashes at once.
2. Keep paid answers.
3. The merge of section 6.
4. Machine names and id renumbering.
5. Push right after each write, and report lost writes.
6. Holds, when a second machine should run jobs.

First check in a new project: how many clashes have actually happened, and between whom. In the first project both
recorded ones were job against job, so step 1 removed the known risk in about a day.

## 11. What was tried

| claim | how it is known |
|---|---|
| Conditional push of a ref: one winner in 20 of 20 simultaneous races | run, local bare repository |
| Some holds of a batch taken and others refused in one push | run, local |
| Publish and release in one push, both or neither | run, local |
| Squashed commits come back | run, local |
| A file-sync stand-in tells both machines they won | run, two folder copies; no sync service run |
| Merge rules of section 6 | worked through as plain data; section 6.1's newest-wins rule not tried at all |
| Hosted git service, real network failure, push time | not run |

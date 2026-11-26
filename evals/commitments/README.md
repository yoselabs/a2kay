# commitments eval (a2kay-ptj9.17)

How well the filing job (a2kay-ptj9.16) reads a call into proposed tasks. Field quality is a prompt fact: it is measured
here, per field, not guessed. Offline: a stub filer, no model, no vault. Not part of `just check`.

```bash
uv run just eval commitments                      # the real read-the-call job, model faked: a row per field
uv run python -m evals.commitments --stub oracle  # the gold replayed: every row 1.00 (proves the harness)
uv run python -m evals.commitments --stub wrong   # a deliberately wrong filer: every field row under 0.5
uv run python -m evals.commitments --min 0.8      # exit 1 when any recall or precision is under the bar
```

## Output contract (the seam to the job)

A filer takes the loaded gold (its calls: id, date, speaker map, roster projects, transcript) and returns one dict per
task: the ptj9.9 task fields `assignee`, `owed_to`, `firmness`, `due`, `due_approximate`, `project`, plus `derived_from`
(call ids) and `excerpts` (passages). `stubs.py` holds the stubs; the real job is another filer of that shape.

## Gold

`gold/calls/*.yml` ten fictional calls (Acme, Fabrikam; Robin Vale, Ada Example, Mina Quill, Tobias Marsh, Lena Orchard;
dates in Jan-Feb 2026), `gold/tasks.yml` 18 tasks: firm, hedged and unaccepted; volunteered and asked-of; relative and
period dates; restatements across calls; two unmatched speaker labels; one past-tense statement that is no task.
Loading refuses an excerpt that is not in its call.

Conventions: a restated commitment is one task, firmness/due/due_approximate are the first statement's (the job's merge adds a call and a passage, nothing else); an approximate
due is the end of the named period and scores by year-month; an unmatched speaker label gives no assignee and no owed_to;
project is root unless the call has one confirmed roster project (the item goes under it even when the model names none, a2kay-ptj9.4) or the words name it (root, None and "" are all unknown).

## Scoring (`score.py`)

A predicted task matches the gold task whose excerpt it overlaps. Per field, recall is over gold tasks that have a value,
precision over predicted tasks that have one (a spurious task's values are wrong). Rows: `task` (found at all), `assignee`,
`owed_to`, `firmness`, `due`, `due_approximate`, `project`, `dedupe` (the exact `derived_from` set on exactly one task).

## The real job (`--stub job`)

`just eval commitments` (default) and `--stub job` run `read-the-call` (a2kay-ptj9.16) in-process over a temp
vault built from the gold, its model faked (`ScriptedModel`, no live call): `oracle` answers from the gold the way a perfect
reader would, `job-blank` hears nothing (`--stub job-blank`). So the score is the job's own rules, not a model's reading.
Nothing is tuned to the gold; the misses below are the job's.

Job misses at the time of writing (a2kay main 089eee22), all from a correct reading:

| field | miss | gold task |
|---|---|---|
| owed_to | an organisation is never linked (the pack holds people only) | acme-invoice |
| due | "by the 30th" (a day of the month) gives no date | acme-invoice |
| due | "the week of the 16th" gives no date | cutover-window |
| due | "by the end of the quarter" gives no date | onboarding-checklist |
| due | "Wednesday of next week" is read as the period "next week" (Friday, approximate), the weekday is lost | migration-plan |
| due_approximate | follows the dates above: set on migration-plan, missing on the other three | |

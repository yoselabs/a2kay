# commitments eval (a2kay-ptj9.17)

How well the filing job (a2kay-ptj9.16) reads a call into proposed tasks. Field quality is a prompt fact: it is measured
here, per field, not guessed. Offline: a stub filer, no model, no vault. Not part of `just check`.

```bash
uv run just eval commitments                      # the gold replayed by the oracle stub: every row 1.00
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

Conventions: a restated commitment is one task, firmness/due/due_approximate are the latest statement's; an approximate
due is the end of the named period and scores by year-month; an unmatched speaker label gives no assignee and no owed_to;
project is root unless one confirmed project or the words name it (root, None and "" are all unknown).

## Scoring (`score.py`)

A predicted task matches the gold task whose excerpt it overlaps. Per field, recall is over gold tasks that have a value,
precision over predicted tasks that have one (a spurious task's values are wrong). Rows: `task` (found at all), `assignee`,
`owed_to`, `firmness`, `due`, `due_approximate`, `project`, `dedupe` (the exact `derived_from` set on exactly one task).

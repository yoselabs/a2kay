# Filing eval harness (a2kay-wl94.20)

Cold agents file fictional call, 1:1 and dictation material into a generated ~345-entity vault; a script
counts what they left. It replaces the scratch scripts of evals 1 and 2. Run by hand, **outside
`just check`** (a run needs a model-driven agent; nothing here calls one). Only the log parsers, the
fixture plan and the answer key's consistency are tested in the gate (`tests/evals/test_filing_measure.py`, `test_filing_fixture.py`).

It lives under `evals/` with the other evals (ADR 0067), so it is linted and type-checked with them; its
parser and fixture tests are `tests/evals/test_filing_*.py`. It fits the convention loosely: it calls no
model itself and has subcommands, not one `--out-dir` run, so `just eval filing` only reports SKIPPED and
`just eval-filing <subcommand>` is the entry point.

## What is in it

| file | what |
|---|---|
| `fixture.py` | `build_plan(seed)`: the vault as `entity create` batches, all 19 kinds, 5+ projects, decoys, shared first names, name variants incl. Cyrillic. Replayed through the real CLI, so every file is one the write path accepted. |
| `material/*.md` | The four tasks: `client` (client call), `internal` (internal call, Russian), `oneonone` (1:1), `dictation`. Fictional: Robin Vale, Acme, Fabrikam, Contoso. |
| `material/answer_key.yml` | Per task: the units a careful filer files, the accepted kinds, who may be named as speaker, the seeded call, the speaker map, the right parent and the decoys. Next to the material on purpose. |
| `runs.py` | `prepare_run`: one isolated folder per run (below). |
| `measure.py` | Parsers + the numbers. |
| `mcp_tap.py` | Logging stdio tap for the MCP cohort. |

## One run, end to end

```bash
# once: the template vault (~1.5 min; it replays 344 creates through the CLI)
just eval-filing vault --out /tmp/eval/template

# per run: a fresh folder (refuses to reuse one), prints the exact prompt and a Claude Code command
just eval-filing prepare --template /tmp/eval/template --run-dir /tmp/eval/runs/client-cli-built-1 \
    --task client --cohort cli --index built

# give the agent the printed prompt (a person pastes it, or an orchestrating agent starts it);
# the agent writes into its run folder only

# afterwards
just eval-filing measure /tmp/eval/runs/client-cli-built-1 --show-pairs
```

Many runs at once: `just eval-filing batch --template ... --root /tmp/eval/runs` makes every
task x cohort x index x k folder (`-n 3`, `--boundary-n 5` for tasks that hold a boundary unit; l0-challenge
section 7, points 2, 4, 9) and writes `RUNS.md` with every prompt and command. Then
`just eval-filing measure --root /tmp/eval/runs --out report.md`.

## Isolation (what eval 2 got wrong)

A run folder holds `vault/` (own copy, own git history), `cfg/` (own config home: graph, search, audit),
`scratch/` (the only place the agent writes), `material/` (own copy), `kay` (CLI wrapper) or `mcp.json`
(MCP), `prompt.txt`, `run.json`, and the baseline of the vault before the agent. Two runs share nothing but
the read-only template and the a2kay checkout under test (`--repo`, default this one).
Models are faked (`A2KAY_FAKE_MODELS=1`); the real vault is never opened.

By default a file under `scratch/` is **not** an allowed attach source (eval 2's rule, and 4 of its runs
hit it writing minutes with `--body-file`). `--attach-scratch` allows it, for a run that is not about that.

## Variables

- **cohort**: `cli` (the wrapper `kay`, logs `calls.log` / `out.log`) or `mcp` (the stdio server behind
  `mcp_tap.py`, logs the same two files). Syntax dominates cost, so a run uses one surface.
- **index**: `built` runs `admin reindex` at prepare; `unbuilt` does not (the first call catches up the graph
  only). Run both and compare; do not let it happen by accident.
- **task**: `client`, `internal`, `oneonone` seed a conversation with the transcript attached and
  `minutes: pending`; `dictation` seeds none.

## What `measure` prints

Per group (task / cohort / index), medians with ranges unless a total: calls per run, calls to first create,
usage errors (argparse, bad JSON, MCP schema) by class, write refusals by code, tracebacks, failed calls
recovered by a later success of the same verb, find by words / recents / listing, whether the first
find-by-words showed the right parent, entities filed, filed under target / decoy / other, provenance
covered (`derived_from` / `source_lost` / `evidence`) per kind, entities with excerpts, minutes written and
`pending` cleared, speakers mapped as the key, duplicates (a second conversation, a repeated title or alias),
entities deleted in the vault's history (a contamination alarm). Then per unit of the key: the kind each
run filed it as, filed by all, kind agreement, right kind, right attribution.

Pairing a unit with an entity is a regex heuristic (title hits count double, one entity serves one unit).
`--show-pairs` prints the pairing; check it by eye the first time, and fix `match` in the key, not the code.

## Left out

- Tokens per run: the harness does not see subagent usage.
- Excerpt quality: `with_excerpts` counts entities that carry any; whether they point at the right passage is by hand.
- A judge of body text; the numbers are structural.

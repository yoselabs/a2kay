## Why

The agent review of the MCP server (`docs/research/mcp-feedback/09-benchmark.md`) was a one-off:
hand-picked questions on the real vault, graded by the agent that ran it. Nothing in the repo
tested *questions*: no fixture had the shapes that broke the agents (volume past a page,
renumbered ids, omitted defaults, a 90K body, sensitive neighbours), and nothing asserted the
answer to a question, its size or its privacy. No fix could be shown to help, and a regression
could not be caught.

## What Changes

- `tests/coldvault/`: a seeded, fictional cold vault (`build_cold_vault(root, seed=7)`) with the
  real vault's traps: renumbered ids carried as aliases, mostly-`active` projects, omitted
  defaults, a 90K project body, one migration stamp on every node, unquoted dates, a canaried
  sensitive set. Hand-written anchors (`anchors.yml`) carry every entity a question is about;
  `filler.py` adds seeded volume; `manifest.py` computes ground truth from the files.
- `tests/coldvault/questions.yml`: questions and privacy probes written in mcp-wire-v2 vocabulary
  (`find`/`read`/`intro`), each with an expected answer, a byte ceiling and the capability tags
  it `needs`.
- `tests/contracts/`: one MCP call per question over the in-memory fastmcp client, asserting the
  answer and the size; a canary sweep over every response; fixture-shape guards; and
  `_legacy.py`, which maps the v2 calls onto today's tools until mcp-wire-v2 lands.
- The search index is brought up warm before the first text question (lexical build, then every
  embedding), as a served index is once `search-warm` has drained. The bench predates
  search-cold-start; against a cold index hybrid runs keyword-only, which made q17 XPASS by
  accident (no vector leg to add unrelated calls), not because entity hits landed.
- The ratchet: `CAPABILITIES` in `tests/contracts/_cases.py`. A case whose `needs` are not all
  landed runs as `xfail(strict=True)`, so the change that makes it pass turns the suite red
  until it adds its tag.
- `Makefile`: `pytest --dist loadgroup`, so one xdist worker builds the cold vault and loads the
  embedding model once instead of once per worker.

## Capabilities

### New Capabilities

### Modified Capabilities

None. The change adds tests and a test fixture; no runtime behaviour moves, and no capability
spec describes the test harness. The questions file is itself the statement of what each case
asks for. Marked `skip_specs` in `.openspec.yaml`.

## Impact

- New: `tests/coldvault/`, `tests/contracts/`. Changed: `Makefile` (`--dist loadgroup` on
  `test`, `test-fast`, `cov`).
- Slice 1 only: six questions (q03 q05 q06 q09 q14 q17) and four privacy probes (p01 p05 p06
  p09). The agentic layer (`evals/cold_agent/`) and the remaining questions are later slices.
- Later changes flip named cases by adding their tag to `CAPABILITIES`.

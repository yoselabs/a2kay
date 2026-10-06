## Why

The 2026-10-03 fill ("full K text into the entities July summarised", vault commit b3b887bd)
appended each K document after the July migration's summary instead of replacing it. 293
entities now hold the same note twice: a short rewrite, then the original (bead a2kay-yf1s; the
2026-10-06 reviewer saw it as "body twice"). Search sees the text twice and reads pay for both.

## What Changes

- **A `bodies` step in `a2kay-migrate lift`** (the owner chose option A): where an entity's body
  is some text followed by its K file's text (from the K file's first `# heading`), the K text
  stays. Each part of the text before it (the preamble and each section) moves after the K text,
  under `## From the July summary` with its heading one level deeper, unless the K text covers
  it: three quarters of its words occur in the K text and it links nothing the K text does not.
- A part that is a leftover frontmatter block (every line `key: value`, a continuation or a list
  item, `---` fences allowed) is no summary: that entity is skipped and counted.
- Like every lift step: a report until applied, then one commit, `updated` put back.

On the real vault (dry run): 293 entities; 87 summaries dropped as covered, 206 keep 355 parts; 5
skipped for a leftover header.

## Capabilities

### Modified Capabilities

- `migration-delta`: the content lift gains the `bodies` step.

## Impact

- `src/a2kay/services/migration/lift.py`; `tests/services/migration/test_lift.py`.

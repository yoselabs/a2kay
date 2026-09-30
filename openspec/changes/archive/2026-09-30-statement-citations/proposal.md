## Why

60 statements in kay-vault carry web citations ("Title — https://…") in `evidence`, a link field
the store refuses to save plain text into (a2kay-lgl.5). A one-off citation is not an entity: the
kernel constitution says a bibliography of one-line citations nothing will look up again is noise.
Alex chose (2026-09-30) to keep them as text on the statement, not as 60 new `source` files.

## What Changes

- The core `statement` kind gains `citations` (`list[string]`): where the claim came from, as
  text. It is not evidence: it sets no strength, and the claim stays `asserted` until evidence
  links an entity.
- A citation that a second entity cites can still be promoted to a `source` by
  `extract-shared-sources` later; nothing here changes that job.

## Capabilities

### Modified Capabilities

- `ontology-engine`: `statement` gains `citations`.

## Impact

kay-vault moves its 60 text citations out of `evidence` into `citations`.

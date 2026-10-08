## Why

`find(text="P160")` counted 1,288 R189 signals as `name` matches (a2kay-p0h0.16): each carries an
alias like `P160:S102`, which starts with `P160`. The project ranked first, as it should; the
signals were not names for P160, they are numbered entries under it.

## What Changes

- The name tier's prefix half skips a title or alias that goes on from the text with `:` or `/`.
  Such an entity is still found when its text mentions the code.

## Impact

- `services/graph_store.py` `nodes_prefixed`. Measured on the live vault: `P160` now has 2 name
  rows instead of 1,289; the total stays 1,289 because every R189 signal's body cites
  "prose: P160 …" in its Sources line, which is a real text match.

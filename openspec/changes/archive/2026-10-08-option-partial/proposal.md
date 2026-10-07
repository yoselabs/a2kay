## Why

mcp-feedback r4 §3.3: the migration mapped K's mechanism status `partial` to `built`, so 31 half-built
options counted as done and dropped out of `@live`; `option/100` read `built` while its own Trail
recorded "built → partial". Bead a2kay-p0h0.78.

## What Changes

- Option `status` gains `partial`, in the `live` class.
- Vault: the kind updated; the 31 options whose K mechanism was `partial` re-marked (joined by
  `extra.k_source`; the other 16 `built` were `built` in K). Live options 118 → 149.

## Impact

- Spec: option-kind "An option links to its evidence".
- Code: `bootstrap/packs/kernel/ontology/option.yml`. Vault: `.a2kay/ontology/option.yml`, 31 options.

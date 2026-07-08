## Why

Step 4 gave evidence entities an authored `strength` that overrides the kind
default and feeds the derived statement `basis`. But the `artifact` kind declares
`strength` as a bare `type: string`, so two things are wrong:

1. **No value validation.** `strength: banana` validates clean today — a typo or a
   made-up tier silently becomes a strength the basis derivation then ignores,
   quietly weakening evidence that should have counted.
2. **Not self-describing.** When the agent loads the ontology it sees `strength`
   as "any string" and has no way to know the acceptable tiers, so it can only
   guess the vocabulary.

The `strength` tiers are a closed set (`corroborated`, `documented`; `asserted` is
the un-authorable floor). A closed set wants an enum.

The field engine already supports enum end-to-end — `FieldSpec.enum` compiles into
the validator, the meta-schema accepts it, the ontology store round-trips it, and
`ontology.describe` already surfaces it to the agent. The only thing missing is the
`enum` on the one field. This change closes that gap: an authored `strength` outside
the tier set is rejected, and the allowed values are visible in the ontology.

## What Changes

- The `artifact` kind's `strength` field gains `enum: [corroborated, documented]`.
- An authored `strength` outside that set now raises a validation finding (was
  silently accepted).
- The allowed tiers are discoverable through `ontology.describe` (already surfaced;
  now populated for this field).
- No engine change — enum support already exists. No change to basis derivation,
  the graph, or any other kind.

## Impact

- Affected specs: `ontology-packs` (the authored-strength-override requirement).
- Affected code: `bootstrap/packs/kernel/ontology/artifact.yml` (one field).
- Behavior: stricter validation on `artifact.strength`; no migration needed (no
  shipped artifact authors an out-of-tier strength).

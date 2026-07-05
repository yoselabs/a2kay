# entity-crud

## REMOVED Requirements

### Requirement: List summary title resolves through the kind's label field

**Reason**: Alias-aware summary title was read-side compat for the legacy corpus, now rejected. `list_` reads `frontmatter.get("title")` directly, correct for all kinds once `title` is the single label field.

**Migration**: None.

### Requirement: Convert preserves identity across kind change

**Reason**: The `convert` verb (entity kind-change) is inert — no bootstrap kind declares any `allowed_conversions`, so every call fails `conversion_not_allowed`. Removed under the "carry only what is read now" rule, together with `allowed_conversions` and the convert-time container→leaf childless-downgrade guard (which has no other caller). The shape model (`infer_shape`/`effective_shape`/shape-consistency check) is independent and unaffected. Re-add kind-change with a real use-case and configured conversions.

**Migration**: None — no kind permitted any conversion, so no existing behavior is lost.

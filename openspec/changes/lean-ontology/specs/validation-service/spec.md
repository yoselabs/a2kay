# validation-service

## REMOVED Requirements

### Requirement: Required-field presence honors field aliases

**Reason**: Alias-aware presence was read-side compat for the legacy corpus, now rejected. `_check_required_fields` reverts to canonical-key existence (`f.name not in frontmatter`).

**Migration**: None — A2K writes canonical field names, so required-field presence is exact key existence.

## REMOVED Requirements

### Requirement: stage container nested one level under project or research
**Reason**: `stage` has 0 instances in the vault; a stage is a value, not a container (ontology-v2 D8).
**Migration**: Children carry a `stage` string field; a project lists its stages in `stages`.

### Requirement: stage nests under research too
**Reason**: Same as above.
**Migration**: Same as above.

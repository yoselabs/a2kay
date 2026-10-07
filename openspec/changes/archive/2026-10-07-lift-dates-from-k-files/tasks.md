## 1. Dates from the K files

- [x] 1.1 Tests first in `tests/services/migration/test_lift.py` (`_dated_world`), one per new scenario. Verify: they fail before 1.2
- [x] 1.2 `services/migration/lift.py`: K values from the K file first; `created` clamped to `updated`; capture floor replacement; capture birth time (injectable `born`); call date from the id. Verify: 1.1 passes
- [x] 1.3 Dry run on the owner's vault; counts against the review: created 486 (review 485), birth 45 (45), calls 12 (12), decisions 17 (18; one has only a body date), floor replaced 41 (48), clamped 96
- [x] 1.4 Apply with the daemon stopped (vault 54eb0d2d, 649 written, 0 refused); `a2kay graph validate_vault` 0 broken refs, 0 schema findings
- [x] 1.5 `make check` green

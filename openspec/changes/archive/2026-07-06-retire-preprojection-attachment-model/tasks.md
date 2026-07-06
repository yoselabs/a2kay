# Tasks

## Code — remove the dead `raw_signal` type

- [x] Delete `src/a2kay/bootstrap/ontology/raw_signal.yml`
- [x] Delete `src/a2kay/bootstrap/templates/raw_signal.md`
- [x] Remove `"raw_signal"` from `BOOTSTRAP_TYPE_NAMES` in `src/a2kay/bootstrap/install.py` (10 → 9)
- [x] Remove the `raw_signal` `allowed_relation` entry from `src/a2kay/bootstrap/ontology/project.yml`
- [x] Remove the `raw_signal` `allowed_relation` entry from `src/a2kay/bootstrap/ontology/research.yml`
- [x] Update the `src/a2kay/bootstrap/__init__.py` docstring "10 types" → "9 types"

## Tests — reconcile the bootstrap count 10 → 9

- [x] `tests/test_bootstrap.py`: `test_bootstrap_type_count_is_ten` asserts 9 (rename to `_is_nine`); drop `raw_signal` from `_EXPECTED_SHAPES`; adjust the "all ten" test names/comments to nine
- [x] `tests/routers/test_meta_router.py`: `len(out.ontology) == 9`
- [x] `tests/routers/test_admin_router.py`: `health.types_registered == 9`
- [x] `tests/core/test_meta_schema.py`: `len(yml_files) == 9`

## Verify

- [x] `grep -rn raw_signal src tests` returns nothing (dead type fully gone)
- [x] `openspec validate --strict retire-preprojection-attachment-model` passes
- [x] `make check` green whole-tree (no carve-outs)
- [x] Real-vault read-only smoke stays green

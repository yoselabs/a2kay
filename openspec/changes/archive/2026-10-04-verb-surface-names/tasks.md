## 1. Tests first

- [x] 1.1 Unknown name raises at decoration (each of `read`/`write`/`list_`), message names it and the allowed set
- [x] 1.2 Empty `surfaces=()` raises
- [x] 1.3 Known names mount in canonical order; omitted mounts on all three

## 2. Implementation

- [x] 2.1 `Surface` Literal in `routers/_base.py`; `_expose` raises
- [x] 2.2 Router `_CLI`/`_SPOKE` constants typed `tuple[verb.Surface, ...]`
- [x] 2.3 `make check` green; `openspec validate verb-surface-names --strict`

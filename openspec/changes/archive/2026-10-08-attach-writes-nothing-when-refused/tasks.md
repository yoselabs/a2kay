## 1. Attach before write

- [x] 1.1 Tests: refused create leaves no entity (path, type); refused update changes nothing; symlink refusal names its target.
- [x] 1.2 `_stage` reads and checks before the write; the store gets the bytes.
- [x] 1.3 `make check` green.

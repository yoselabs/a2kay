## 1. Merge extra on update

- [x] 1.1 Tests: adding a key keeps the others; a `null` key is removed (top level and nested);
      an update without `extra` leaves it untouched; a non-mapping `extra` replaces; over MCP.
- [x] 1.2 RFC 7396 merge of `extra` in `core/item_merge.merge_fields` (both stores).
- [x] 1.3 `update` description names the rule.
- [x] 1.4 `make check` green.

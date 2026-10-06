## 1. Tests first

- [x] 1.1 Unit tests in `tests/core/test_sections.py`: `wire_len`, the lead rule (separator preamble, bare title, giant table, long line), preamble line parts, byte-folded outline and its line-part fallback
- [x] 1.2 Router tests with long fixtures (thousands of words and many headings, no headings, one giant table): response bytes ≤ `READ_BYTES`, non-empty lead, every heading reachable as a section, section reads lean and within budget, `"*"` whole
- [x] 1.3 Wire test: the bytes the MCP client receives are what the budget measures
- [x] 1.4 Tighten cold-vault q04 / q04b `max_bytes`

## 2. Implementation

- [x] 2.1 `core/sections.py`: budgets in wire bytes, lead rule, outline fit
- [x] 2.2 `services/entity_view.py`: whole-response budget, lean section shape; `EntityRead.section`
- [x] 2.3 `read` description says what happens
- [x] 2.4 Body-rewriting callers read with `section="*"`
- [x] 2.5 Spec delta, `openspec validate read-fits-a-client --strict`, `make check` green

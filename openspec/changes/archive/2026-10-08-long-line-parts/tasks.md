## 1. Long lines are readable

- [x] 1.1 Tests: a 60K-char line is read to its end by following outline ids; each part comes back whole; parts cover the line at word breaks; an out-of-range part is none.
- [x] 1.2 `line_parts` cuts an over-budget line into `lines:N:A-B`; `_lines` opens one.
- [x] 1.3 Test + code: a chunk inside a long line names its characters; search schema 7.
- [x] 1.4 `make check` green; restart the daemon (index rebuild).

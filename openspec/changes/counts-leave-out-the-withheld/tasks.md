## 1. Counts leave out the withheld

- [x] 1.1 Tests: `read.link_counts` children == `find(parent).total` == row `children` under MCP (restricted and private child), and under the CLI
- [x] 1.2 Test: `intro.stats.nodes_total + Σ sensitive` == the CLI's `nodes_total`
- [x] 1.3 Test: `intro.stats.broken_refs` == `len(graph.broken_refs())` under the same principal, CLI and MCP
- [x] 1.4 `link_rows` counts a child only when the caller can see it
- [x] 1.5 `broken_refs_seen(visibility)` serves the listing and the `intro` count
- [x] 1.6 `stats_section` counts entities in one pass for `nodes_total` and `sensitive`
- [x] 1.7 `make check` green

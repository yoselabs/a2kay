## 1. Shelf seam

- [ ] 1.1 Agree D2 with the shelf session (evolve `mcp-bridge` or a new piece); the piece lands
  there with its own tests and tag
- [ ] 1.2 Pin it in a2kay

## 2. Tests first

- [ ] 2.1 `tests/test_cli_through_server.py`: a read beside a server returns within 0.5 s, and the
  CLI process imported neither `a2kay.app` nor `fastmcp` (`sys.modules` in a child run); a stale
  `cli.url` with no owner runs as the owner
- [ ] 2.2 `tests/test_cli_parity.py`: the cached verb table equals a fresh walk of the routers
- [ ] 2.3 Use-case scenario (owner domain): a CLI write from inside the serving process arrives
  as principal `cli`

## 3. Implementation

- [ ] 3.1 The verb table: derive, write, read (D3)
- [ ] 3.2 Rendering, exit codes and error rehydration in an app-free module (D4)
- [ ] 3.3 `__main__`/`verbs.main`: decide from `cli.url` first; the light call; fall back as D1
- [ ] 3.4 `tests/usecases/steps/owner.py`: run the CLI on a worker thread; `@process` scenarios
  keep the real child (D5); `STEPS.md`

## 4. Verify

- [ ] 4.1 Measure `a2kay admin history_status` beside a running `a2kay serve`, before and after
- [ ] 4.2 History, owner and job scenario durations, before and after (a2kay-ih1o)
- [ ] 4.3 `openspec validate cli-fast-path --strict`; `uv run just check`

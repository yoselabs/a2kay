# a2kay — start here

**`AGENTS.md` is the canonical working agreement — read it first.** It holds:

- **§1 Definition of Done** — `make check` green across the whole codebase, no carve-outs.
- **§2 Conventions** — tests-first, `async def` verbs, the OpenSpec change flow, read-only real vault,
  the local primitive-shelf ledger.
- **§3 The shelf — shared micro-software you consume.** How a2kay depends on
  [the shelf](https://github.com/yoselabs/shelf) (git + tag), co-develops locally (uncommitted path
  override), and **contributes back** (promote, don't fork). Reach for the shelf first; adopt only if
  DEEP · STABLE · WINS; promote substrate a second consumer would want.

Design docs live under `docs/`; every change goes through `openspec/`.

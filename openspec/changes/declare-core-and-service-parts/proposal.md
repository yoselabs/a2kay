## Why

Architecture review candidate 6. `core` and `services` are flat packages that mix levels,
so a leak between levels is invisible to `lint-imports`: the entity model imported file
I/O for its `Document` type, and four modules read or wrote markdown themselves —
discovery and the meta router through `frontmatter_io`, the bibliography through plain
`read_text`, which no contract could see.

## What Changes

- `Document` moves to `core/document.py`; `frontmatter_io` reads and writes it.
- Discovery and the bibliography read through the file storage (`files.walk.read_document`);
  the context overlay is written by `files.documents.write_document`.
- The markdown-owner allowlist drops from 9 entries to 6.
- New contract: the core model never imports core I/O or runtime.
- New contract: storage adapters import no other service.
- A test fails when a contract names a module that no longer exists.
- No module moves: the parts are stated in contracts, not subpackages.

## Capabilities

### Modified Capabilities

- `layer-contract`: core and services parts are import contracts.

## Impact

No wire or behaviour change. Discovery now treats an unreadable kernel or overlay as absent
instead of raising.

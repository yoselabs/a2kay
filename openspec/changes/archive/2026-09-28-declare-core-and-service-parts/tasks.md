## 1. Leaks
- [x] 1.1 `Document` to `core/document.py`
- [x] 1.2 Discovery and bibliography read through `files.walk`; overlay written by `files.documents`
- [x] 1.3 Markdown allowlist: drop discovery, meta router, attachments, memory store; add `files.documents`

## 2. Contracts
- [x] 2.1 Core model contract; storage adapter contract
- [x] 2.2 Test: every module a contract names exists
- [x] 2.3 `openspec validate declare-core-and-service-parts --strict`; `make check`

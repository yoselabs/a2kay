## 1. Tests first
- [ ] 1.1 Ask kind: answer validated against options; excluded from search; asker applies and deletes
- [ ] 1.2 Notices: new ask announced once per session; 30-minute open-count reminder; silence otherwise
- [ ] 1.3 Drop folder: an adopted file creates an ask; answering classifies it
- [ ] 1.4 `intro` `asks` section at L0 and L1
## 2. Build
- [ ] 2.1 Core `ask.yml`, template; search exclusion
- [ ] 2.2 Session notice state on the MCP server; one-line notice on tool results
- [ ] 2.3 `adopt_inbox` creates and resolves asks; remove the `inbox` section and `unlinked_inbox`
## 3. Done
- [ ] 3.1 `openspec validate asks --strict`; `make check`

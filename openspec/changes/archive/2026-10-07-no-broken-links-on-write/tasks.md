## 1. No broken link on write

- [x] 1.1 Tests: create/update/edits adding a link to nothing or to several are refused with near
      names; links that bind, self-links and code spans pass; an old broken link does not block;
      a private near name is not offered; rename with and without a referrer; delete refused with
      the links, forced delete reports them.
- [x] 1.2 `LinkResolver.mention_findings`; checks in create and update; alias on rename; delete.
- [x] 1.3 Existing tests that wrote links to nothing; `make check` green.

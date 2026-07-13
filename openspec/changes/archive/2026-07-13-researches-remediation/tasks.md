# Tasks — Researches Remediation

## 0. NEW folder added post-census (2026-07-11, Alex-flagged) — MUST migrate
- [x] 0.1 `Researches/158-customs-clearance-used-electronics/readme.md` — DONE.
      → research/293 (5 statements, country table + method + open items in body;
      linked project/127 + company/59). K stamped `entity: research/293`.

## 1. Pilot (proves the two unproven mechanisms)

- [x] 1.1 Binary pilot: create one `artifact` under research/159 (R004) with a
      real contract PDF as `role: source` attachment; verify
      `projection_status: done` + projected body. On failure: halt task 5,
      record in `a2kay/docs/backlog.md`.
      → DONE `artifact/Doe-ea-pdf`, fidelity high. Jobs inert in local
      serve + MCP inline-bytes unusable → out-of-band recipe codified in
      runbook §4; engine findings logged in `a2kay/docs/backlog.md`.
- [x] 1.2 scoping_doc pilot: one small folder (R017, 1 file) via sonnet agent;
      verify entity shape, no `{{ }}` placeholders, cross-links resolve.
      → DONE 4 scoping_docs under research/171. Found template self-reference
      bug (`parent: {{ parent }}`) → runbook I11 + backlog entry.

## 2. scoping_doc backfill (~130 files, 22 folders, excl. R008/R129)

- [x] 2.1 Batch A (sonnet): R013, R017✓, R026, R028(analysis files only), R031,
      R033, R036, R037(analysis files; hypotheses stay deferred)
      → DONE 33 scoping_docs, verified. Flagged skips for D10 ledger: R031
      `rounds/` archive, R037 registers/logs/sources (follow-up pass).
- [x] 2.2 Batch B (sonnet): R044, R047, R074, R078, R133, R136, R139–R143
      → DONE 29 scoping_docs, verified. Flagged for D10/§5: R133 F01-F05
      named-individual dossiers (→ project-132), R047 sources kept as one
      bibliography, R208/R209 deliberate prior condensations left as-is.
- [ ] 2.3 SCOPE CORRECTION (2026-07-11): a full folder census found the
      original "~22 folders" estimate was ~3-4x low. ~58 more research folders
      carry the un-migrated `analysis.md`/`decisions.md`/`sources.md` trio (or
      more) that the bulk pass flattened and had ZERO scoping_docs. Confirmed via
      graph_query (only 68 scoping_docs exist, all from A/B/pilots). Excludes the
      already-deferred R008 (180 files) + R129 (52 files). Split into batches C-F.
- [x] 2.3 Batch C (sonnet): 001 002 003 005 006 007 009 010 011 012 014 015 018 019 020 021
      → DONE ~28 scoping_docs. 001/002 were pre-migrated as artifact/source; 018
      empty stub. Flagged for later passes: 007/009 sources.md (69KB/51KB, 90+
      cites each → bulk-source pass), 001 source stubs un-transcribed.
      → CRITICAL FINDING (verified on decision/23,28): the 2026-07-09 decision-
      promotion pass left EVERY `decision/N` with `parent:"{{ parent }}"` literal
      (I11), empty body (Context/Decision/Consequences blank), unfilled
      status/date, and some LOSSY statements (decision/28 dropped 2/8 points +
      Makefile snippets). Substance survives in `statements`; graph containment
      works via path. Expands task 3.1 into a fix pass (see below).
- [x] 2.4 Batch D (sonnet): 022 023 024 025 027 029 030 032 034 035 038 039 040 041 042 043
      → DONE 27 scoping_docs (~37 min on fast path). Skips: 027/039 empty stubs,
      040/041/042 prior scope-notes honored, 043 analysis (4342 lines, K-only).
      Bulk-source flags: 043 sources (126 cites). Decision registers un-promoted:
      024/029/030/034 → task 3.1/3.1b.
- [x] 2.5 Batch E (sonnet): 045 048 049 050 070 072 073 075 077 080 082 083 085 086 087 091 092
      → DONE (crashed on API drop after 10 folders; remainder re-run with
      idempotency guard). 33 scoping_docs across 13 folders; 050/073/087/092
      skipped per their vault Note-on-scope (→ D10 partial-status ledger).
- [x] 2.6 Batch F1 (sonnet): 004 097 107 108 114 115 118 119 120 121 122 123
      → DONE 21 scoping_docs. 121 empty scaffold (skipped). Also fixed I11 on
      decision/13-15 in-place. Flag: 119/decisions.md = 23-decision register
      (D001-D023) unpromoted → biggest decision-debt item for task 3.1.
- [x] 2.7 Batch F2 (sonnet, large): 128-homelab 145 146 148 151 153(18) 154(12) 155
      → DONE. 153 adoption-package (14 modules) + 155 pilot/ code deferred per
      scope-notes (→ artifact/zip + code-ontology decisions). F2 also wrote I12
      stamps into K for its own folders (A-F1 stamps still owed).
- [x] 2.8 SCOPING PHASE COMPLETE (2026-07-11): I9 census — 0 folders with
      sub-corpus missed; 215 scoping_docs total; only 008/129 bulk deferred.
- [x] 2.9 I12 FOLDER-LEVEL STAMP PASS (2026-07-11): 134 K research readmes now
      carry `entity: research/<id>` (132 written mechanically via slug-join +
      2 self-stamped). 0 dups, 0 deletions, 0 pre-existing in HEAD. Skipped: 5
      NO-README folders (049/075/077/080/082-slugs — sub-files already carry
      granular `entity: scoping_doc/…` stamps, traceable via graph) + 213
      (vault-native, no K source). Sub-file granular stamps already done by
      batch agents. Projects/ folder stamps still owed (separate pass).

## 3. Decision promotion + evidence backfill

- [x] 3.1 Promote inline decision registers (sonnet) — DONE. 82 new decisions
      across 9 folders (incl. 119's D001-D023 → 22 entities, 043's D2-D24,
      031's D1-D21, 036/024/034/026 registers). tpm decision re-minted as
      decision/76; orphan `156/.../0001-input-metric-wbr.md` removed.
- [x] 3.1b Decision FIX pass (sonnet) — DONE. 65/70 repaired (parent, status/date,
      body, restored lossy K content), 5 pilot-clean. Zero `{{ }}` remain.
      Flags: (a) tpm decision `156/.../0001-input-metric-wbr.md` orphaned by id
      collision w/ creatine decision/1 — needs re-mint (→ promotion pass);
      (b) partially-promoted registers: research/160,162,164,169,180,185.
- [x] 3.2 Evidence backfill sweep (sonnet) — DONE. 12 statements backfilled
      (196×4, 209×3, 210×5) + earlier 162/164/200. Correctly left empty: 168
      (own benchmark scores, no external URL) + 208 (internal 21-agent design
      experiment). 186/188 statements carry NO `evidence` field (attribution/
      claim-style, project-shaped folders) — not `evidence:[]`, out of scope,
      no defect. Content byte-identical, read-back verified (I7).

## 4. Sources + ownership

- [~] 4.1 R153 `source` children — RECLASSIFIED (2026-07-11). Ontology does NOT
      permit `source` as a child of `research` (server rejects `parent`:
      `child_type_not_permitted`). `source` is a flat top-level `Sources/` type
      linked via `[[source/id]]` wikilinks. This "3 sources" item is a small
      instance of the DEFERRED bulk-source promotion (backlog) — folded there.
      Nothing lost (sources in K/153 sources.md, I12-stamped, cited in research).
- [ ] 4.2 R028 re-route per I10: link research/187 ↔ owning Projects entities;
      migrate R028-only content to owners; no duplication — PENDING user call
      (backlog rates it "probably fine to leave condensed permanently").

## 5. Binaries (gated on 1.1)

- [x] 5.1a R004 contract set — DONE. 4 remaining signed PDFs (EA_appendix, NCA,
      Consent Appl., Order on Employment) attached as artifacts under research/159
      via out-of-band recipe §4. All fidelity=high, has_raw=true, verified (I7).
      Full 5-PDF signed employment set now in vault, OCR-searchable.
- [ ] 5.1b R026 ×3 + R028 ×7 binaries — PENDING user call (client-engagement
      deck/deliverable renders; backlog rates low-marginal-value, safe in K).

## 6. QA gate (independent, sonnet)

- [x] 6.1 Mechanical re-census — PASS. Reverse slug-diff (K↔vault): 141 K folders
      all accounted (140 → vault entities + 027-claudebox verified-empty scaffold).
      0 nothing-lost gaps. Caught+fixed 1 missed I12 stamp (K/079-mcp-azure →
      research/213, a slug-rename the join couldn't see; now stamped).
- [x] 6.2 Fidelity re-grade (independent sonnet, 5 content-rich folders) — 4 A +
      1 B, no C, no regressions. B = research/270 (a2kit-audit) dropped 2 real
      sub-sections. First 10-folder agent stalled on infra watchdog (read-only,
      no side effects); re-ran leaner.
- [x] 6.3 Residual fix — research/270: appended 2 statements (Map-artifact
      recommendation + Concepts authoritative-definition map), 8→10, existing 8
      byte-identical, read-back verified (I7). B cleared.

## 7. Close

- [x] 7.1 Updated `a2kay-vault/backlog.md` (remediation status + ledgered
      deferrals: R028 re-route, R026×3/R028×7 binaries, R153 sources→bulk-source).
      Runbook §6 note added (Researches-side gaps closed; Projects-side open).
- [x] 7.2 `graph_validate_vault` — 84 broken_refs, ALL classified false-positive
      (≈65 evidence strings, ≈8 plain names/aliases, ≈11 illustrative example
      wikilinks in PKM-design prose); zero real dangling. Validator defect logged
      engine-side (`a2kay/docs/backlog.md`). Final `sync` at close.

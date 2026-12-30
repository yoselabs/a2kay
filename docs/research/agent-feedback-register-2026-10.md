# Agent feedback register, 2026-10-28/29

One register for nine filing-session reports plus the R190 follow-up prompt. Epic: `a2kay-ba8o`. Written so a
fresh session can continue without the chat. Beads are the source of truth; this file is the index and the reasoning.

## 1. Sources

| id | session / project | date | what it filed | form |
|---|---|---|---|---|
| S1 | Contoso hiring (3 calls, 2 candidates) | 2026-10 | conversations, scorecards, assessments, 1 question | ranked list, 8 items |
| S2 | Filing session (persons, observations, options...) | 10-28 | ~25 creates/updates | ranked list, 9 items |
| S3 | TV purchase research (`research/tv-for-zephyr-garden-apartment`) | 10-28 | options, assessments, sources | 8 findings |
| S4 | Teams meeting + chat thread (Vale, Ames, Robin) | 10-28 | 3 persons, 2 conversations, 8 observations | maintenance prompt, 8 items |
| S5 | iOS game research (`doc/games-preferences`, `profile/me`, `inbox/318,323,280`) | 10-28 | docs, profile | prompt, 9 items; "verify against code" |
| S6 | Adventure Works presale | 10-28 | 2 orgs, 3 persons, 5 obs, 6 assessments, 12 options, 7 questions | friction list, 9 items |
| S7 | Northwind / Tailspin reorganization | 10-29 | 3 conversations, docs, 7 persons | 13 vault items + 4 tool frictions |
| S8 | Contoso all-hands audit (`doc/acme-all-hands-announcement-contoso`) | 10-28 | task to audit | not run: no a2kay MCP or vault in the cloud session |
| S9 | HCLS AI Readiness offering | 10-29 | 1 conversation, project, 5 docs, 3 obs | 4 items |
| D1 | Stages for projects (Contoso close-out) | 10-28 | design brainstorm | questions answered, no bead yet |
| R190 | Research R190 follow-ups (platform, packs, guarantees) | 10-29 | prompt, 4 sections | verification only so far (section 6) |

Raw texts of S1-S6 and S9 were sent verbatim to the `a2kay local session` (7c1909) in three messages.

## 2. How each claim was judged

- Code: this checkout, rebased on origin/main `3f253cf` (a2kay main as of 2026-10-29).
- Probe: a throwaway pytest using `fastmcp.Client` against `fastmcp_server_from_components`, same-host and
  remote (`same_host=False`). Deleted after use. `uv run just test-fast -n0 -s tests/test_zz_probe.py` pattern.
- Vault: **the devbox has no live vault.** `~/.config/a2kay/default` is an Oct 20-21 index (9,480 nodes, no vault
  path); `/tmp/claude-1000/*-vault` and `untangle` are Oct 16-20 migration copies. Anything from Oct 28-29
  (games docs, `profile/me`, Northwind reorg, Adventure Works docs, HCLS) needs the vault session.
- **Server-build skew.** The current build refuses unknown arguments, lists `queries`/`items`/`refs`, prints the
  `no_excerpt` enum. Several reports say otherwise, so they probably talked to an older server. Each feedback doc
  in the vault records `a2kay_version`: read it before acting (`a2kay-p0h0.1`).

## 3. Verdict register

Verdicts: **real** (reproduced or confirmed in code), **deliberate** (works as designed; the design is the question),
**stale?** (does not reproduce on main), **fixed** (changed in the working tree), **vault** (needs the live vault).

### Errors that dead-end (theme B)

| item | sources | verdict | justification | bead |
|---|---|---|---|---|
| excerpt_missing despite excerpts; empty enum; shape undocumented | S1.1, S6.1, S9.2 | **stale?** + **fixed** (message) | exact shapes accepted on main, local and remote; a record spelled as the transcript filename gives two findings that read as one. Message now says "N excerpts given, for X" / "no excerpts given" and that excerpts go in `fields`. `at`/`#n` is only parsed, never checked against the transcript; not stated how `#n` counts; `find(fields=[excerpts])` refused | `a2kay-ba8o.1` |
| `sensitive` shape unknown | S2.1, S3.2 | **real** | `Sensitive = {level, reason}` (wire/models.py); schema shows only `default: null`; boolean refused | `a2kay-ba8o.3` |
| `find(queries=...)` silent fallback | S4.1, S5.2 | **stale?** | main refuses unknown top-level args (`unknown_argument`) and lists `queries`; item-level malformed shape still to reproduce | `a2kay-ba8o.10`, `.4` |
| `$ref` scope across calls | S4.3 | **real (ux)** | `ref_as` resolves per call by design; the error does not say so | `a2kay-ba8o.11` |
| link-label rule inconsistent | S3.4 | **real** | `_label_finding`: label must share a word with names/aliases; accepted/refused set looks like word-overlap luck | `a2kay-ba8o.13` |
| body link to a later item in a batch | S5.7, S9.3, R190.4 | **mostly refuted** | `[[$ref_as]]` in bodies works (project + doc-to-doc probed, all created). A real `[[doc/x]]` naming an explicit-id item is refused; a dependent of a failed item shows only `dependency_failed` | `a2kay-ba8o.26`, `.37` |
| doc ref vs placement path | S2.3 | **real** | `[[person/x/docs/y]]` not an alias of `doc/y`; candidates unrelated | `a2kay-ba8o.5` |
| deictic inside quotes | S2.4, S4.5 | **real** | `_DEICTIC` scans the whole title; observation titles refuse at write | `a2kay-ba8o.6` |
| root kinds under `parent` | S1.4 | **real** | `children_of()` omits root kinds; link is the `projects` field | `a2kay-ba8o.2` |
| "Unknown tool" after reconnect | S2 | **probably harness** | main already says reconnect on `unknown_argument` | `a2kay-ba8o.9` |
| remote description names `attach`/`body_file` | S9.1 | **fixed** | remote server drops them from the schema (`_LOCAL_PATH_PARAMS`) but the description kept naming them; now replaced by "cannot read your files... Import folder"; test red/green | `a2kay-mfzm` (comment) |

### Batch ergonomics (theme C)

| item | sources | verdict | bead |
|---|---|---|---|
| `ref_as -> ref` map in results; ids not in item order; non-atomic | S3.5, S6.3 | **real** (order is by dependency) | `a2kay-ba8o.14` |
| `validate_only` | S1.5, S6 | **real** | `a2kay-sdz9` |
| `body_file` per item, `create(from=inbox/..)` / absorb | S5.5 | **real** | `a2kay-ba8o.24` |
| near_matches inside one batch / date prefix / show score | S2.8, S3.6, S4.4, S6.9 | **real** (wl94.3 thresholded but not enough) | `a2kay-ba8o.8`, `.15` |

### Search honesty (theme D)

| item | sources | verdict | bead |
|---|---|---|---|
| total 0 beside related rows; absent vs withheld; 500-char cursors | S2.7, S3.1, S4.2, S5.1d | **real** | `a2kay-ba8o.7`, `a2kay-6x01.40` |
| OR in `find` | S6.4 | **real** | `a2kay-ba8o.27` |
| alias/name above body, filler stripped, aliases as trigger phrases | S5.1c | **plausible**; needs `evals.retrieval` vs base (memory: ranking changes need the real eval) | `a2kay-ba8o.21` |
| "did you mean" noise | S5.9 | **stale?** CUTOFF 60 (WRatio); the three named suggestions score 30/45/53 against the slug | none |

### Weight (theme E)

| item | sources | verdict | bead |
|---|---|---|---|
| `intro` 15-20 KB, repeated rules, summary mode | S1.7, S4.8, S6.5 | **real** | `a2kay-3ujo`, `a2kay-4ayk` |
| `version_conflict` returns an 11 KB body | S5.6 | **deliberate** (`a2kay-p0h0.21` added `details.current`); drop body above a threshold | `a2kay-ba8o.25` |
| docs > 12 KB read as `~part`; ASCII-diagram lint | S6.6 | **real** | `a2kay-ba8o.28` |
| 114 KB project body | S3 | **confirmed** on the Oct 16 copy (118,235 bytes / 1,690 lines) | `a2kay-ba8o.17` |

### Provenance, authorship, time (theme F; one grill with `a2kay-6x01.9`)

| item | sources | bead |
|---|---|---|
| several transcript files per call, gap, cut | S1.3 | `a2kay-71o7` |
| conversation id with local time or date-only | S4.6, S6.2 | `a2kay-ba8o.12` |
| spoken verdict has no citable record | S5.4 | `a2kay-ba8o.23` |
| tool/agent as author; chat-session record kind | S6.7 | `a2kay-ba8o.30` |
| question requires `derived_from` or `source_lost` | S6.8 | `a2kay-ba8o.31` |
| `reported_at` vs `about_time` vs `date` | S2.9 | `a2kay-df9l` |
| circular evidence passes silently | S3.8 | `a2kay-ba8o.16` |

### Sensitivity (theme G; one grill)

| item | sources | verdict | bead |
|---|---|---|---|
| no inheritance; set by hand 14 times | S1.6, S2.6 | **deliberate**: `derive_sensitivity` passes down containment only, "a link passes nothing" | `a2kay-gem6` |
| partner section in `doc/games-preferences`, no sensitivity | S5.8 | **real**: only `person.yml` declares a default (private); doc/inbox none; create does not warn | `a2kay-gem6` (comment) |
| whole-entity sensitivity mixes a confidential incentive program into a Northwind call | S7.11 | **real**, same decision | `a2kay-gem6`, `a2kay-ba8o.34` |
| profile Preferences never reach an agent | S5.1a,e | **deliberate**: `connect_pitch` uses title/role/employer only, never the body, capped at 600 chars | `a2kay-ba8o.19` |
| `intro` lists standing docs | S5.1b | **real** | `a2kay-ba8o.20` |

### File ingress (theme H)

| item | sources | verdict | bead |
|---|---|---|---|
| scratchpad not an attach root; upload by bytes; transcript from file | S1.2, S2.5, S3.7, S4.7, S9.1 | **real**; off-host servers refuse file args by design (ADR 0034) | `a2kay-mfzm` |
| `Import/` sidecar (parent, kind, title) | S9.1c | **real**, needs decision | `a2kay-ba8o.36` |
| paths outside the vault in bodies/`source` | S5.3 | **real**; memory content never migrated | `a2kay-ba8o.22`, `a2kay-fmj1.17` |

### Structure (theme I)

| item | verdict | bead |
|---|---|---|
| Stages (D1) | recommended: new `stage` kind (child of project; status, seq, dates, goal, exit_criteria), `stage: link[stage]` single-valued on pages and conversations, validated against the entity's projects, `project.stages` dropped, no stage folders. Depends on scoped ids `a2kay-6g7p.22` (in progress, lease expired). Not yet filed as a bead | none yet |
| project current stage / pipeline example | real | `a2kay-rj2w` |

### Vault data and the call pipeline (theme J, needs the live vault)

| item | evidence | bead |
|---|---|---|
| calls tagged to the wrong project | Oct 16 copy: 107 of 255 tagged calls have an `event_title` sharing no word with the project; 101 from one bulk pass at `updated=2026-10-07T22`; titles built from the project name. Owner confirmed Fabrikam/Zephyr, Northwind/Litware, Wingtip/Contoso are unrelated. List: `/tmp/claude-1000/call-project-mismatch-2026-10-16.csv`, detector `/tmp/claude-1000/call-project-mismatch-detector.py` | `a2kay-ba8o.35` |
| Zephyr conversation title/body | same cause; the project migrated (active), not withheld | `a2kay-ba8o.18` |
| call import stalled since 2026-10-19; 2026-09-29 call absent | no a2kay Calls importer exists (`a2kay-6x01.7`, `6x01.22`, `a2kay-fmj1.6` open) | `a2kay-ba8o.32` |
| transcript name mangling (Northwind, persons) | needs decision: normalizer vs search expansion | `a2kay-ba8o.33` |
| Northwind 13 vault items | for the vault session | `a2kay-ba8o.34` |
| Adventure Works migration artefacts | titles = filenames, truncated ids, prose checklist | `a2kay-ba8o.29` |

## 4. Decisions only the owner can make

1. Sensitivity: warn only, inherit through links, or a per-session default (`a2kay-gem6`).
2. Profile Preferences at connect time: pointer, verbatim within a budget, or neither (`a2kay-ba8o.19`).
3. Chat statements and agent/session authors (`a2kay-ba8o.23`, `.30`).
4. Questions without a source (`a2kay-ba8o.31`).
5. Conversation id time handling (`a2kay-ba8o.12`); multi-file transcripts (`a2kay-71o7`); `reported_at` (`a2kay-df9l`).
6. Stages design (D1).
7. Transcript name normalization (`a2kay-ba8o.33`).
8. File ingress: upload by content vs `Import/` sidecar (`a2kay-mfzm`, `a2kay-ba8o.36`).
9. Reconciliation of mis-tagged calls: generic recurring meetings untagged or an internal project; batches by event title or one table (`a2kay-ba8o.35`).
10. Commit the two working-tree fixes (section 5).

## 5. Work state

- Branch `worktree-bridge-cse_01HdmdQcEULvWRxcRMTJu5Kg`, rebased on origin/main `3f253cf`. **Nothing committed.**
- Uncommitted, gate green (`uv run just check`, 109 s):
  - `src/a2kay/mcp/server.py`: off-host create/update descriptions drop `attach`/`body_file`, add one note.
  - `src/a2kay/services/excerpts.py`: `excerpt_missing` says what was received and that excerpts go in `fields`.
  - `tests/mcp/test_fastmcp_server.py` (off-host description test) and `tests/usecases/entities/log_an_observation.feature`
    (`@bug:a2kay-ba8o.1`), both red before, green after.
- Sent to the `a2kay local session` (7c1909): theme map, raw texts (3 parts), Zephyr/mismatch findings, the call-pipeline
  question, and a request for the stale-vs-real split using `a2kay_version`. **No reply yet.**
- Another cloud session ("North Wind and Tailspin project research", b085b8) did the Northwind reorg and is blocked on the owner.

## 6. R190 follow-ups: state

Prompt asks four sections; each goes through grill, spec, tickets, tests first, no commit without a yes. Verified so far:

- Beads exist: `a2kay-p9q` (tool-definition cost), `a2kay-dqn`, `a2kay-910`, `a2kay-3km`, `a2kay-9xf`. ADR 0042 is in `docs/adr/`.
  The research entity `research/agent-memory-vs-curated-library-where-a2kay-fits` is **not readable from here** (no vault).
- **Premise check for 1a (tool-definition cost):** on main the tool list has **8 tools**, not 12; output schemas are **absent**
  (`outputSchema` is None, and `test_read_without_an_output_schema...` pins it), so "output schemas are 57%" does not
  hold for this build. Measured JSON chars: descriptions + input schemas 13,017 (full dump 14,744); biggest: find 3,040,
  update 3,211, create 2,523, read 1,692. A comment in `mcp/server.py` cites a 12,288-byte tool-list budget
  (`a2kay-6x01.1`); I found no test pinning it. Re-baseline `a2kay-p9q` before any trimming.
- 1b (`intro_regen`/`profile_regen` budget): only `bootstrap/jobs/profile_regen.py` found under `bootstrap/jobs`
  (others: adopt_inbox, match_evidence, project_attachment); `intro_regen` location unverified.
- 1c (untrusted-vault tracebacks): no existing bead for `TrustRequiredError`; chip task_bea96979 not found by search.
- 4a is `a2kay-ba8o.37` / `.26`; `[[$ref_as]]` already works. 4b `partial_read` + `force`: not yet checked.
- Not started: section 2 (gap check, low-trust marker, health surfacing), section 3 (grills for dqn, 910, 3km, 9xf).

## 7. Order of work

1. Read `a2kay_version` in the feedback docs; split stale from real (vault session).
2. Commit the two fixes on the owner's yes; then cheap refusal/batch fixes: `.14`, `.26`, `.6`, `.8`, `.11`, `.10`.
3. Three grills: provenance (F), sensitivity (G), stages (D1). R190 section 3 grills alongside.
4. Weight (E), ingress (H), structure (I), R190 section 1 after re-baselining `a2kay-p9q`.
5. Vault cleanup (J) from the vault session.

## 8. Owner decisions, 2026-11-03

The Mac server is the one in use, so it was stale against main; Sol is current. Commits approved and made.

| topic | decision | bead |
|---|---|---|
| server build | update the Mac to main; show the build in `intro`; then re-check `.4`, `.9`, `.10` | `a2kay-p0h0.1` |
| sensitivity | frozen, no new work, not removed (46 Python files, 106 references; person default private stays) | `a2kay-gem6` (deferred) |
| profile Preferences | one pointer line in the connect text; body stays out; size guide | `a2kay-ba8o.19`, `.20` |
| several transcripts of one call | merge into one file on attach, with a gap marker | `a2kay-71o7` |
| names in transcripts | find-time alias expansion first; import-time normalisation to the entity title later | `a2kay-ba8o.33` |
| call importer | build it; projects left empty; find unlinked calls with `where projects: null` (308 of 614 on Sol) | `a2kay-6x01.7`, `.32` |
| mis-tagged calls | dry-run table in batches by event title; nothing auto-applied | `a2kay-ba8o.35` |
| two writers | allowed; a same-entity conflict locks the knowledge base (ADR 0040) | `a2kay-ba8o.39` |
| files in | scratchpads are attach roots; never upload file content through tokens | `a2kay-mfzm` |
| `Import/` | doubted; decide whether it stays | `a2kay-ba8o.40` |
| stages | needed; as a kind | `a2kay-ba8o.38` |
| find on a miss | no rows; did-you-mean suggestions; withheld count | `a2kay-ba8o.7` |
| `version_conflict` | never return the body | `a2kay-ba8o.25` |
| tool definitions | re-baseline and pin the cap; tokens matter | `a2kay-p9q` |
| R190 | health in `intro` yes; low-trust marker ok; run history is `runs.sqlite`, not duckdb | `a2kay-g0wf` |
| unanswered | `.23`, `.30`, `.31`, `a2kay-df9l`, `.12`, gap-check scope: do not implement, ask | |

Rule for every ticket: tests first, each test within 10 s CPU including subprocess CPU (owner ruling 2026-12-30), tokens matter, one ticket per commit.

# Ontology relations: what the stranded K keys mean, and one way to link

Status: design draft, 2026-10-06. Input to an OpenSpec change; nothing here is built.
Brief: the owner's 2026-10-06 notes (too many ad hoc fields, tags, related, verdict, sources,
call action items, supported_by, person/company). Census scripts:
`scratchpad/extra_census.py`, `scratchpad/shape_census.py` (value shapes, resolution rate per
key), run over the live vault with the installed a2kay. Every count below is from those runs.

## 0. The headline

1. **The big relation keys are already lifted.** The k_frontmatter copies are leftovers, not
   relations waiting for a home:

   | K key (kind) | Declared field it already sits in | Same | Differs (review) | Both empty |
   | --- | --- | --- | --- | --- |
   | `supported_by` (claim, 220) | `claim.evidence` | 213 | 4 | 3 |
   | `contradicted_by` (claim, 220) | `claim.counter_evidence` | 62 | 0 | 151 (+7 not checked) |
   | `addresses` (option, 167) | `option.supported_by` | 141 | 26 | 0 |
   | `from_hypotheses` (decision, 69) | `decision.based_on` | 51 | 4 | 14 |
   | `company` (person, 36) | `person.employment[].company` | 35 | 1 (the value resolves to nothing) | 0 |

   So most of the work is **delete the copy, review the ~35 `differs` rows**.
2. **`signal.feeds` (732) points the wrong way.** 1,212 of its 1,478 signal→claim pairs are the
   same pairs as `claim.evidence`, read from the other end; 234 are in `counter_evidence`; ~30 are in
   neither. `feeds` carries no polarity: the claim already records for or against. It is a
   backlink, and `find(backlinks_of=<claim>, edge="evidence")` already answers it.
3. **A K key under `extra` is not in the graph.** The `extra` field is free-form, and nothing
   inside it becomes an edge (`src/a2kay/bootstrap/core/base.yml:17-19`). The indexer makes an
   edge only from a declared link field, a wikilink in a top-level field, or a declared relation
   (`openspec/specs/graph-index/spec.md:359-377`).
4. **Real gaps are few:** `about` for captures, research and signal clusters (≈1,100 links);
   `blocks` on questions (119 links); 233 P126 "findings" filed as signals that are really claims;
   provenance (`signal.sources`, 780) that is mostly prose; 1,819 call action items.
5. **artifact has a long tail the census brief left out:** ~150 undeclared keys on 3,222
   artifacts. Most are one project's own research method (P126's board: `constitution`, `gates`,
   `band`, `candidate`, `judged_against`…). That is method, not ontology. It goes to the body, or
   is dropped.

## 1. Ground truth, grouped by concept

Shapes: `code` = a K short id (`H206`, `S528`, `M301`, `C10`, `P057`); `wikilink` = `"[[…]]"`;
`text` = prose ≥60 chars. Res = how a value resolves vault-wide: one / many / none. Examples
are scrubbed.

### 1.1 "X backs / undercuts Y" (epistemic)

| Key (kind, n) | Shape | Res | Example | Concept |
| --- | --- | --- | --- | --- |
| `supported_by` (claim 220) | list[code] → S-codes | 1,295 one | `[S206, S207, S513]` | claim ← signal support. Already in `evidence` |
| `contradicted_by` (claim 220) | list[code], 151 empty | 245 one | `[S932]` | claim ← signal against. Already in `counter_evidence` |
| `feeds` (signal 732) | list[code] → H-codes | 1,558 one | `[H111, H510]` | the inverse of the two above, no polarity |
| `feeds` (claim 11, artifact 10) | list[code] → H | 65 one | `[H205]` | claim/doc feeds a claim: the target `depends_on` it, or has it as `evidence` |
| `addresses` (option 167) | list[code] → H | 296 one | `[H118, H106]` | option backed by the need-claim. Already in `supported_by` |
| `from_hypotheses` (decision 69) | list[code] → H | 85 one | `[H202, H205]` | decision rests on claims. Already in `based_on` |
| `supports` / `damages` / `kills` (signal 166/54/158) | list[code] → F-signals, O-options; `kills` often prose | 78 / 20 / 2 one | `[F133]`, `[O027]`, `["<route-slug>"]` | P126 findings backing or undercutting findings and options |
| `confidence` (claim 222, decision 10, artifact 27, project 10) | low/medium/high | — | `medium` | a confidence level. Not a field (ADR 0043 D4) |

### 1.2 "X is about Y" (subject)

| Key (kind, n) | Shape | Res | Example | Concept |
| --- | --- | --- | --- | --- |
| `cluster` (signal 732) | code C1–C10 | 732 one → artifact | `C10` | the signal belongs to the cluster write-up of one research effort (P160) |
| `project` (capture 299) | wikilink to a repo or project name | 140 one, 155 none | `[[<repo>]]`, `[[Knowledge]]` | the capture is about a project or repo |
| `project` (research 44) | wikilink | 16 one, 29 none | `[[<project-id>]]` | the research serves a project |
| `capability` (capture 92) | list[str\|code] | 21 one (R-codes) | `[R036, "deployment platform"]` | about a research or topic |
| `mentions` (capture 28; call 370 as `{companies, people, projects}`) | names | capture 20 of 70 resolve | `{"people": ["<first name>", …]}` | named in it. Weak, mostly first names |
| `research` (artifact 24), `tests` (artifact 8), `entity` (artifact 10) | code / slug | 17 one | `R140` | the document is about a research or claim |
| `target_skill` (signal 171) | skill name | none | `<skill-name>` | skill-feedback signal about a skill |

### 1.3 "X belongs to project Y"

| Key (kind, n) | Res | Under that project's folder | Elsewhere | Unresolved |
| --- | --- | --- | --- | --- |
| `project` (artifact 519) | 308 one | 422 | 3 | 94 (74 are the template placeholder `<project-id>`) |
| `project` (signal 253) | 226 one | 251 | 0 | 2 |
| `project` (decision 47) | 29 one | 38 | 0 | 9 (7 placeholders) |
| `project` (call 37) | 10 one | — | 14 | 23 (`internal` 21) |
| `parent` / `parent_project` (artifact 151/6) | mostly ambiguous numeric ids (`189`, `125`) | containment | — | — |

The key repeats the folder in 711 of 725 resolved cases, and the folder is already
`contained_in` (graph-index spec, "contained_in and contains expose folder edges").

### 1.4 "X came from Y" (provenance)

| Key (kind, n) | Shape | Res | Example | Concept |
| --- | --- | --- | --- | --- |
| `sources` (signal 780) | list[text] 629, list[str] 64 | 10 one, 476 none | `["person: <owner>, conversation <date>", "prose: R154 readme.md §1.2"]` | a citation, in prose |
| `sources` (artifact 90, decision 6) | K paths and prose | 0 / 5 one | `["/Calls/<date>/<file>.md", "synthesis/risks.md"]` | the documents it was built from |
| `sourced-from` (artifact 17), `inputs` / `inputs_used` (9/7) | list[wikilink], file names | 21 one | `[[researches/153-…]]` | derived from research or docs |
| `source` (signal 40, artifact 30) | str | none | `"<tool> recording, whisper, ru"` | how it was captured |
| `origin` (signal 732) | fleet 257, research 202, owner 102, industry 84, vendor 49, … | — | `fleet` | who observed it. Overlaps `nature` and `attributed_to` |
| `via` (signal 271) | primary 215, synthesis 54, secondary 2 | — | `primary` | how direct. Overlaps `strength` |
| `waves` / `waves_referencing` (signal 8/39) | list[code] W → artifact | 107 one | `[W258]` | the wave doc that produced it, or cites it (a backlink) |

### 1.5 Conclusion

| Key (kind, n) | Shape | Example | Body already has |
| --- | --- | --- | --- |
| `verdict` (research 28) | prose paragraph | "Hypothesis confirmed. <n> projects catalogued. …" | `## Verdict` in 43 research bodies |
| `verdict` (artifact 49) | KILLED / NARROWED / BLOCKED / PARKED, or prose | `NARROWED` | `## Verdict` in 424 artifacts, `## Findings` 307, `## Conclusion` 83 |
| `verdicts` (artifact 33), `verdict_first` (7), `not_killed_on` (11) | P126 method prose | "NONE (§1). Facts and conditions only." | — |

### 1.6 Who

| Key (kind, n) | Values | Concept |
| --- | --- | --- |
| `decided_by` (decision 69), `raised_by` (question 41), `owner` (probe 13) | `session` 75, the owner 48 | agent vs owner: `recorded_by` in the v2 draft |
| `deciders` (decision 30) | `"<name> (<company>)"`, 0 of 64 resolve | the people who decided |
| `author` / `agent` / `owner` (artifact 83/55/23) | P126 agent names (`v-scout`) 70%, owner | which agent wrote it |
| `participants` (signal 21, artifact 6), `attendees` (artifact 30), `audience` (artifact 53) | names with roles | who was there, or who it is for |

### 1.7 Lifecycle and dates

| Key (kind, n) | Home |
| --- | --- |
| `date_observed` 732, `observed` 166 (signal); `decided` 71; `raised` 41; `born` 220; `opened` 13 | domain date (`lift.py:70` `_DOMAIN_DATES` already maps three of them) |
| `supersedes` (decision 74: 67 null; artifact 20) | `superseded_by` on the old entity (the inverse) |
| `incubation_started` 82 / `incubated_at` 79 (capture) | `status: parked`. The dates are history |
| `status` (person 31: active 30; company 21: active 20) | K default. Carries nothing |
| `expires` + `conditions` + `expires_note` (signal 233) | claim fields: see §3, the findings |
| `private: true` (project 11, artifact 8) | `sensitivity: private` (base.yml:25-28) |

### 1.8 Identity and relationship

| Key (kind, n) | Values | Concept |
| --- | --- | --- |
| `company` (person 36) | 35 one | employment. Already lifted |
| `role` (person 8), `location` (person 10) | `"Pre-sales lead"`, `"<city>, <country>"` | employment role; plain attribute |
| `relationship` (project 35, company 18) | client 26/17, internal 6, partner 1 | the relationship with the owner. Declared `project.client` is filled on 7 |
| `agency` (company 17) | one value on all 17 (the owner's employer) | constant, derivable from `profile.employer` |
| `claims` (person 13, project 26) | `[{claim, confidence, entity?, since?}]` | the old K `statement` (ADR 0043 D3) |
| `tags` (person 41 and company 24, declared fields) | `client` 20, `ally`, `gatekeeper`, `colleague`, `healthcare` | half relationship, half topic |

### 1.9 Noise and bookkeeping (drop)

`kind` (every kind; artifact `kind` 1,124 is the one exception, see §5), `id`, `name`, `created`,
`updated`, `type`, `decay_score` (≈650), `relevance_score`, `last_referenced`, `entity` (research
136, a self-reference), `enricher` / `enriched_at` (call 370), `context` (capture 290 — the
working directory path; signal 232 — session dict), `session_id`, `claims-digest`,
`migration_note`, `tags` (research 145: 425 distinct values, 8 of 603 resolve; project 82: 250
distinct; artifact 38; capture 15), `facet` (signal 166, P126 coding `M:RU`/`B:SMB`), template
placeholders (`<project-id>`, `<YYYY-MM-DD>`, `<NN>`: ≈200 values from template files).

## 2. The relation model

Constraint that decides it: **an edge is named after the field it is written in** (ADR 0038 D1/D5;
graph-index spec:364-371), and `find(edge=…)` narrows on that name (`src/a2kay/routers/graph.py:223`,
docstring :236). `read()` returns up to 20 link rows, `{ref, title, edge, dir}`: link fields come
first, then `mention`, then `out` before `in` (`src/a2kay/services/entity_view.py:38`, `link_rows`).

| | (a) typed link fields per kind (today, extended) | (b) one `relations: [{to, as}]` on every kind | (c) hybrid: a few universal typed fields + per-kind typed fields | (d) body wikilinks only |
| --- | --- | --- | --- | --- |
| Edge name | the field (`evidence`) | `relations` for every edge. Getting the `as` value into the edge name needs a new engine rule that reads a value, and a registry of relation types — a second way to declare a link (ADR 0038 rejected "a second format for one thing") | the field | `mention` for every edge |
| `find(edge=…)` | exact | useless (all `relations`) unless that new engine rule is built | exact | `mention` only |
| One-call answer "what supports claim X" | `read(X)`, `edge=evidence` rows | `read(X)`, but every row says `relations`, and the meaning is lost in the row | same as (a) | no: prose mentions mixed with the supporters |
| Validation | `link_target` refuses a decision where a claim belongs | a target-kind check per `as` would need the new registry | same as (a) | none |
| Backlinks | typed | untyped | typed | untyped |
| Tokens | one short key per relation; schema grows one line per field | one key, but each value is a 2-key object (`{to: "[[…]]", as: supports}` ≈ 2× the bytes) | as (a), plus 3 shared names agents learn once | the cheapest to write; reads pay for prose |
| Human edits YAML | `evidence: ["[[signal/s206]]"]` — reads like a sentence | a nested list of maps, easy to mistype `as` | as (a) | edits prose; Obsidian shows it |
| Schema growth | a new field per new need: the ad hoc problem the owner names | no growth, but the vocabulary moves into values nothing checks | grows only by adding a word to a closed list | none |

**Recommend (c).** Keep link meaning in field names, so `find(edge=…)`, validation and backlinks
work unchanged. Move the three relations every kind needs into `base.yml`, so they have one
spelling everywhere. Close the vocabulary: a new relation is a reviewed ontology change, never a
per-kind improvisation. The owner's "global field mapping any entity to any other" becomes
`related` in base. `about: list[link[any]]` is already declared on 7 kinds, so half of that
exists today.

### 2.1 Starting vocabulary (edge names = field names)

Universal, in `base.yml` — on every kind:

| Field | Type | Meaning | Justified by (links that land here) |
| --- | --- | --- | --- |
| `about` | list[link[any]] | the subject: what it is about, or serves | declared and used on claim 206, signal 41, question 39, artifact 10; K: cluster 732, capture project 299, research project 44, capability 21, artifact research/tests 25, resolved mentions |
| `related` | list[link[any]] | see also, no direction claimed | K `related` on 186 entities (research 32, artifact 115, signal 20, capture 9, project 5, decision 5); resolves ≈80 after K-path rewriting |
| `derived_from` | list[link[any]] | provenance: made from, or said in | signal.evidence 47 (renamed), artifact sourced-from/inputs 21, signal waves 14, resolved `sources` |

Per kind — the names that exist today, kept, with one rename and three drops:

| Field | On | Target | In use today |
| --- | --- | --- | --- |
| `evidence` / `counter_evidence` | claim | signal\|source\|call\|artifact | 273 / 68 |
| `evidence` / `counter_evidence` | option, decision | claim | option `supported_by` 170 and decision `based_on` 62, renamed into these. Same edge name, a different accepted-kind set per source kind (ADR 0039 D4 scopes binding by `(source kind, edge)`) |
| `rejected_evidence` | claim | as `evidence` | 0 in the vault, but kept: the `match-evidence` job writes it when the owner answers "unrelated" (`src/a2kay/bootstrap/jobs/match_evidence.py:61`) |
| `depends_on` | claim, option | same kind | 104 / 100 |
| `contradicts` | claim | claim | 7 |
| `superseded_by` | every status kind | same kind | 41 |
| `chooses` / `refuses` | decision | option | (v2 field) |
| `tests` / `settles` / `result` | probe | claim / question / signal | 13 / 12 / 4 |
| `positions` / `answered_by` / `addressed_to` | question | claim\|option / decision\|probe\|signal / person\|company | 0 / 11 / 0 |
| `blocks` (new) | question | option\|claim\|decision | K 119 links on 41 questions |
| `attributed_to` | signal | person\|company | 41 |
| `executed_by` | decision | register_item | (v2 field) |
| Dropped: `refuted_by` (1 use → `counter_evidence` + status `refuted`), `undermined_by` (→ `counter_evidence`) | | | |

Not relations (kept as they are): `contained_in` (the folder), `mention` (body wikilinks),
call `projects` / `people` / `companies`, project `part_of` / `client` / `origin` /
`stakeholders` / `research`, employment `company`.

The rule an agent and the owner learn once: **the entity that concludes lists what it rests on.**
A claim lists its evidence. An option and a decision list the claims they rest on. A signal lists
where it was said. The reverse direction is always a backlink and is never written.

### 2.2 How it shows

```
read("claim/h206") → links: [
  {ref: "signal/s206", title: "...", edge: "evidence", dir: "out"},
  {ref: "project/160", title: "...", edge: "about",    dir: "out"},
  {ref: "option/180",  title: "...", edge: "evidence", dir: "in"},   # an option rests on it
  {ref: "decision/51", title: "...", edge: "evidence", dir: "in"} ]
find(backlinks_of="signal/s206", edge="evidence")   → every claim/option/decision it backs
find(backlinks_of="call/<id>", edge="derived_from") → every signal said in that call
find(backlinks_of="project/160", edge="about")      → captures, research, root signals about it
find(parent="project/160")                           → everything filed in its folder
```

Cost of (c): "everything for project X" takes two calls, `parent=` and `backlinks_of=…, edge=about`.
The alternative is a `project` field that repeats the folder 711 times. Rejected: two ways to
say one thing.

## 3. Research decomposition: one way

ADR 0043 already has the layers. What the vault uses:

```
documents  source 63 · call 587 · artifact 3,222
   │ derived_from
observed   signal 1,326   (nature set on 779; 233 are P126 "findings")
   │ evidence / counter_evidence
believed   claim 688      (open 322 · supported 338 · contested 18 · retired 6 · refuted 2)
   │ evidence / counter_evidence        ▲ tests            ▲ blocks / positions
acted      option 180 ── chooses/refuses ── decision 293    probe 13    question 59
container  research 177 · project 107   (contained_in + about)
lists      register 30 / register_item 106
```

| Kind | Verdict | Why (counts) |
| --- | --- | --- |
| signal | stays | 1,326; the only kind that is dated and cannot be wrong |
| claim | stays; **absorbs 233 P126 findings** | Findings carry `kind: finding` and live in P126. 227 have `expires`; they have `conditions`. ADR 0043 D2 says a finding is a supported claim with `expires`. Their `supports` (53) and `damages` (16) become `evidence` / `counter_evidence` on the claim they back. `kills` (69, mostly prose) goes to the option's `counter_evidence` where it resolves, otherwise to the body |
| claim | **absorbs 3 register_items with `item_kind: hypothesis`** | same rule |
| option, decision, question, probe | stay | each has its own status and its own inbound links (option ← 99 `blocks`; decision 293) |
| research | stays a container | Its conclusion goes in the body (§4.2). It holds no epistemic links of its own: its claims sit inside it |
| register / register_item | stay for lists with their own status | tasks, purchases, meds, risks |
| K `feeds`, `supports` (signal→signal), `waves_referencing`, `supersedes` | go | each is the backlink of a field that is kept |

The link vocabulary is the four pairs already declared: `derived_from`, `evidence` /
`counter_evidence`, `depends_on` / `contradicts`, `tests` / `blocks`. No new epistemic word.
"supported_by" is retired as a name; "what we really use" is `evidence` (273 claims, the most
used link field after the call attendee fields).

## 4. Concrete answers

### 4.1 tags — drop

- What tags did in K: a facet for browsing. Today kind, status, `about` links and search do
  that job.
- Evidence: research tags have 425 distinct values on 145 entities, and 8 of 603 resolve to
  anything. The top tags repeat something stored elsewhere: `client-work` 21 is
  `relationship=client`, `presale` 12 is the project status `presale`, `a2kay` 6 is a project.
- On person and company, `tags` (declared, 41/24) is mostly relationship: `client` 20, `ally`,
  `gatekeeper`, `colleague`. Company: move it to `relationship`. Person: move it to
  `relationship` (private). Drop the topic tags (`healthcare`).
- If a topic ever earns a hub, it becomes an entity that others point at with `about`.

### 4.2 verdict — a body section, not a field

| Kind | Where its conclusion lives |
| --- | --- |
| claim | `status` (open/supported/contested/refuted/retired) + `evidence` |
| option | `status` (chosen/refused/…) + `refused_because` |
| decision | it is the conclusion: title + `consequences` |
| probe | `status` + `result` signals + `## Outcomes` |
| question | `answered_by` |
| research, artifact (report) | **`## Verdict` as the first body section** |

- One name: `## Verdict`, already in 424 artifacts and 43 research bodies; `verdict` keys
  (28 + 49) move into it.
- `read()` returns the body's lead and an outline (`entity_view.py`, `_body_view`), so a
  first-section verdict comes back in one call.
- P126's KILLED / NARROWED / BLOCKED / PARKED labels are status words. They become the option's
  `status` (refused/parked) where the artifact grades an option, and stay in the body otherwise.

### 4.3 sources — typed where they resolve, body where they are prose

- `derived_from` holds the references that resolve: a source, call or artifact entity. Today 10
  of 486 signal citations resolve; K-path rewriting (`lift.py:636` `_links`) raises that.
- The rest goes to the body as `## Sources`, one line each, with a wikilink when an entity exists
  (a `mention` edge). This section already exists in 203 artifacts and 60 research bodies.
- Provenance queries:
  - "where did this come from": `read(x)`, rows with `edge=derived_from`
  - "what came from call C": `find(backlinks_of=C, edge="derived_from")`
  - "cited anywhere": `find(backlinks_of=C)`
- `origin` (signal 732) fills `nature` where it is empty (547 signals): fleet → experience,
  vendor → announcement. It fills `attributed_to` when the value is the owner (102). `via` fills
  `strength`: primary → documented, secondary → reported. The 54 `via: synthesis` signals are
  claims filed as signals: list them for review.

### 4.4 call action items — body checklist; promote to a task when acted on

- Today: 1,819 items on 342 calls, each `{text, owner: me|others|unclear, owner_name, confidence}`.
  Owners: me 832, others 817, unclear 170.
- **Recommend:** the enricher writes a `## Action items` checklist in the call body:
  `- [ ] (me) …`, `- [ ] (<name>) …`. An item becomes a `register_item` in a tasks register only
  when someone tracks it, with `derived_from: [[call/…]]`. That is the decompose-on-reference rule
  (ontology-v2 draft).
- Why not a signal per item: 1,819 new entities, none linked to and none with a status. Those
  are the two conditions for minting an entity, and they fail.
- Why not a field: no lifecycle. "What do I owe" across calls is then a text search, not a filter.
  See open question 2.
- `events` (calendar match, 370) and `mentions` (370): the attendees step already turned
  participants into `people` / `projects` / `companies` (`lift.py:77` `_ATTENDEES`). `mentions`
  names that resolve to exactly one entity go to `about`; the rest are dropped and counted.

### 4.5 person / company

| Field | Decision |
| --- | --- |
| person → company | `employment[]` (k pack `employment.yml`): 38 filled; the K `company` value is already there in 35 of 36. K `role` (8) → `employment[].role` |
| person `status`, company `status` | drop (K default `active`, 50 of 52) |
| person `location` (10) | new plain field `location: string` on person |
| person / project `claims` (13/26) | body section `## Known` (fact, confidence, since). Mint a signal or claim with `about` only when something links to it (ADR 0043 D3) |
| company `relationship` (18) | `relationship: enum[client, partner, vendor, prospect]`, also filled from `tags: client` |
| company `agency` (17) | drop: one value, the owner's employer, derivable from `profile.employer` |
| project `relationship` (35) | open question 4 |
| `private: true` | `sensitivity: private` |

## 5. Migration mapping

`→ ✓dup` = the value is already in the declared field; delete the copy after the
subset check. `inv` = written on the target entity, not the source. `body:§` = a body section.

| Kind.key | n | New home |
| --- | --- | --- |
| claim.supported_by / contradicted_by | 220 / 220 | ✓dup `evidence` / `counter_evidence` (review 4) |
| claim.feeds | 11 | inv: target `depends_on` |
| claim.confidence / born / kind / name | 222 / 220 / 222 / 222 | drop / domain date / drop / titles step |
| signal.feeds | 732 | drop (backlink of `evidence`); report the ~30 pairs in neither field |
| signal.cluster | 732 | `about` → cluster artifact |
| signal.date_observed / observed / captured | 732 / 166 / 25 | domain `date` (dates step) |
| signal.sources | 780 | resolvable → `derived_from`; rest → body:§Sources |
| signal.origin / via | 732 / 271 | fill empty `nature` / `attributed_to` / `strength`; `via: synthesis` → review list |
| signal.project | 253 | drop (251 nested) |
| signal.kind=finding (+ expires, conditions, supports, damages, kills) | 233 | convert to claim; supports/damages → target `evidence`/`counter_evidence`; kills → option `counter_evidence` or body |
| signal.subtype / expected / actual / target_skill / context / session_id | 239 / 167 / 167 / 171 / 232 / 232 | skill-feedback signals: expected/actual → body; target_skill → `about` when it resolves; the rest drop |
| signal.probes / probe | 166 / 20 | body (P126 probe codes collide with K project codes; never resolve vault-wide) |
| signal.facet / waves_referencing / waves | 166 / 39 / 8 | drop / drop (backlink) / `derived_from` |
| call.action_items | 370 (1,819 items) | body:§Action items |
| call.events / mentions | 370 / 370 | drop / resolved-one → `about` |
| call.enricher / enriched_at / project | 370 / 370 / 37 | drop / drop / `projects` where it resolves (`internal` → drop) |
| capture.project / capability / mentions | 299 / 92 / 28 | `about` |
| capture.context / decay_score / incubation_* | 290 / 287 / ~80 | drop / drop / `status: parked` if not triaged |
| research.project / related | 44 / 32 | `about` / `related` |
| research.verdict | 28 | body:§Verdict (first section) |
| research.tags / entity / decay_score | 145 / 136 / 110 | drop |
| option.addresses | 167 | ✓dup `evidence` (renamed from `supported_by`; review 26) |
| option.kind / permanent | 170 / 5 | drop |
| decision.from_hypotheses | 69 | ✓dup `evidence` (from `based_on`; review 4) |
| decision.supersedes | 74 (7 real) | inv: old `superseded_by` |
| decision.decided / decided_by / deciders | 71 / 69 / 30 | domain date / `recorded_by` / body:§Deciders |
| decision.project / confidence / kind | 47 / 10 / 119 | drop |
| question.blocks / raised / raised_by | 41 / 41 / 41 | `blocks` / domain date / `recorded_by` |
| probe.cost / opened / owner | 13 | body / domain date / `recorded_by` |
| project.tags / relationship / claims / private | 82 / 35 / 26 / 11 | drop / open Q4 / body:§Known / `sensitivity` |
| project.related | 5 | `related` |
| person.company / role / location / status / claims | 36 / 8 / 10 / 31 / 13 | ✓dup `employment` / `employment.role` / `location` / drop / body:§Known |
| company.status / relationship / agency | 21 / 18 / 17 | drop / `relationship` / drop |
| artifact.kind | 1,124 | `doc_type` where empty |
| artifact.project / parent / parent_project | 519 / 151 / 6 | drop (containment) |
| artifact.related / relates | 115 / 7 | `related` (after K-path rewriting) |
| artifact.sources / sourced-from / inputs / inputs_used | 90 / 17 / 9 / 7 | `derived_from` where it resolves; else body:§Sources |
| artifact.verdict / verdicts / verdict_first | 49 / 33 / 7 | body:§Verdict |
| artifact.research / tests / entity | 24 / 8 / 10 | `about` |
| artifact.feeds | 10 (54 links) | inv: claim `evidence` |
| artifact.supersedes / private | 20 / 8 | inv: `superseded_by` where it resolves / `sensitivity` |
| artifact.author / agent / owner | 83 / 55 / 23 | `recorded_by` (agent/owner); agent name → body |
| artifact P126 method keys (constitution, gates, target, band, candidate, judged_against, desk_cycle, buyer_*, population_frame, instrument, …) | ≤85 each | body (a front table) or drop. Report each key's count |
| bookkeeping everywhere (§1.9) | ≈4,000 | drop |

`recorded_by: enum[owner, agent]` is the one new base string field. The v2 draft already lists it
(created_by / recorded_by, so agent and owner writes can be told apart).

### 5.1 What the lift step needs

A seventh step, `relations`, in `src/a2kay/services/migration/lift.py`. It goes after `links`,
so K paths are already anchored, and it follows the existing shape: `Change` carries only its
fields, `Step.note` collects review lists, `render` prints counts and refs and never values
(`lift.py:46`, `:102`, `:689`).

1. **A rule table** `(kind, key) → (target field | inv field | body section | drop, accepted kinds)`,
   generated from §5. A key with no rule stops the step: the conversion maps every value or stops
   (ADR 0043, "Rejected: a grace mode").
2. **Duplicate check first.** If the resolved K values are a subset of the declared field, delete
   the key. Otherwise count `differs` and list the ref; never merge silently.
3. **Scoped resolution**, in order. Anything still `many` goes to review.
   1. Within the accepted kinds and the entity's own container subtree.
   2. Within the accepted kinds, vault-wide.
   - K codes resolve only inside their own corpus: P126 `P057` is a probe there, not
     `project/57`. Bare numbers (`125`, `189`) resolve 5 ways today and never resolve vault-wide.
4. **Inverse writes** (`supersedes`, `feeds`) become a `Change` on the target entity. Two writes
   to one target are merged into one `Change`.
5. **Nothing is lost.** An unresolved name goes to the mapped body section as plain text (a
   `## Related` / `## Sources` line), so a forward reference can still bind later.
6. **Placeholders** (`<project-id>`, `<YYYY-MM-DD>`, `<NN>`) are detected and dropped, with a
   review list. They mark template files, and template files may need deleting.
7. **Finding conversion** (233 signals → claims) is a type change. It needs the move machinery of
   `ontology_v2.py`, not a field `Change`. Plan it as its own step, `findings`, before
   `relations`, so the `supports` / `damages` links resolve to the claims.
8. **Base link fields bind correctly:** a kind's schema already carries the base fields at load
   (`ontology_store.py:230`, `inherit_fields`), so `link_scopes` (`graph_indexer.py:385`) sees
   `about` / `related` / `derived_from`. They are `link[any]`, so no kind scoping is lost.
9. **Dry-run report** per key: `matched / duplicate / differs / ambiguous / unresolved→body /
   dropped`. Review lists: differs, ambiguous, `via: synthesis`, placeholders, ~30 `feeds`
   orphans. After apply, an `extra.k_frontmatter` left empty is removed.

## 6. Open questions for the owner

| # | Fork | Default |
| --- | --- | --- |
| 1 | `related` as a frontmatter field (validated and listed in `read()` as `edge=related`) or only a body `## Related` section (`mention` edges, zero schema) | **Field in base.** The owner asked for a global field, and it keeps "see also" apart from incidental prose mentions |
| 2 | Call action items: body checklist, promoted to a `register_item` when tracked; or an inline kind `action_item` on call (a graph node per item, so "what do I owe" is a filter) | **Body checklist.** No status lifecycle means 1,819 nodes would go stale. Revisit when a task flow exists |
| 3 | `blocks` as its own field on question (119 links), or folded into `about` | **Own field.** "What is blocking option X" is a status question, and `about` would hide it among 1,100 subject links |
| 4 | project/company `relationship` (client 26/17): a kept enum, or derived from `client` being filled | **Enum on company only.** On a project, `client: link[company]` says it; fill `client` from the K value where it resolves |
| 5 | Rename option `supported_by` / `undermined_by` and decision `based_on` to one pair, `evidence` / `counter_evidence` (≈230 entities touched) | **Rename.** One spelling of "rests on" across the believed and acted layers is the "one way we link it" the owner asked for. Touches: `option.yml` and `decision.yml` in the kernel pack, the specs `option-kind` and `ontology-v2-conversion`, the vault copies. `match-evidence` reads only claims, so the job does not change |
| 6 | Rename `signal.evidence` (47) to `derived_from`, and make provenance universal | **Rename.** `evidence` on a signal means "where it was said", and on a claim "what backs it": one word, two meanings. Touches: `signal.yml` in the kernel pack, the spec `signal-kind`, `base.yml`. Not the `match-evidence` job: it reads the claim's `evidence` only (`match_evidence.py:10`, `:61`) |

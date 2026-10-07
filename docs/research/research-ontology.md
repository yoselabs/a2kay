# Research — how strong systems model research knowledge (→ a2kay research ontology)

2026-10-07. Scope: how argument mapping, intelligence analysis, scientific knowledge graphs,
note systems, decision records and agent-memory designs model "a question, what we found, how
sure, based on what" — and what a2kay's research ontology should take from them. Input to an
OpenSpec change; nothing here is built.

**Fixed, not re-opened** (owner decisions): a research is a question plus its reasoning; findings
are `claim`s backed by `signal`s and `source`s; the body summarizes. A hypothesis is a claim with
status `open`. Projects and researches take the same child kinds; a part lives under whoever made
it, others link to it.

**Read with:** ADR 0043 (ontology v2), `docs/design/ontology-relations.md` (relation model, §3
research decomposition, §4.2 verdict), `docs/glossary.md` (signal, claim, question, probe,
decompose only on reference), kernel kinds in `src/a2kay/bootstrap/packs/kernel/ontology/`.

**Counts** are from `ontology-relations.md` (census of 2026-10-06). The a2kay MCP server was
unreachable during this pass, so no live numbers; the private vault was not read.

**Sources checked 2026-10-07.** Primary text read directly (PDF → text) for Heuer [3], the
Tradecraft Primer [4], ICD 203 [5], discourse graphs [12], ORKG [10], Generative Agents [20],
Zep [21], A-MEM [22]. Fetched pages for the rest. Items marked **one pass** (one pass, not cross-checked) were seen in one
source only (a secondary page, or a search summary) and not cross-checked.

---

## 0. Verdicts at a glance

| # | Source | What it models | Fit for a2kay |
|---|---|---|---|
| 1a | IBIS (Kunz & Rittel 1970) [1] | issue → position → argument pro/con | **adapt** — already `question` → `positions` → `evidence`/`counter_evidence` |
| 1b | Toulmin (1958) [2] | claim, grounds, warrant, backing, qualifier, rebuttal | **adapt** — warrant/qualifier stay prose; no fields |
| 2a | ACH (Heuer 1999, ch. 8) [3] | hypotheses × evidence matrix, diagnosticity, disprove first | **adapt** — matrix is derivable from the graph; no new field |
| 2b | Structured analytic techniques [4], ICD 203 [5] | key assumptions, quality of information, confidence ≠ likelihood | **adopt** as guidance; **supported**: a2kay's signal/claim split |
| 3a | Nanopublications [6][7] | assertion + provenance + publication info | **supported** — signal/claim + `evidence` + git history already cover it; **skip** RDF |
| 3b | Micropublications [8] | claim ← statements/data/methods, supports/challenges, minimal→maximal | **adopt** the minimal→maximal idea; **skip** the class set |
| 3c | SEPIO / ClinGen [9] | assertion ← EvidenceLine (strength, direction) ← EvidenceItem | **skip** — strength on the link is the rejected option (b) |
| 3d | ORKG [10] | paper → contribution → problem/method/result; comparison tables | **skip** for kinds; a comparison is a body table |
| 4a | Zettelkasten / evergreen notes [11] | atomic, concept-oriented, densely linked notes | **adopt** "title is the claim"; **refuted** as a write rule for agents (see E) |
| 4b | Discourse graphs (Chan et al. 2024) [12] | QUE / CLM / EVD / SOURCE + informs/supports/opposes | **supported** — nearly a2kay's model; its field data argues against bulk decomposition |
| 4c | Tana supertags [13], Roam/Logseq block refs | typed nodes with field templates; refs to sub-page blocks | **skip** — a2kay's kinds already are supertags; block refs: one pass |
| 5 | ADR (Nygard) [14], MADR [15], Y-statements [16] | decision with context, options, consequences | **adopt** (already): a decision cites claims, not a research |
| 6 | Agent memory / research agents [17]–[23] | memory stream + cited reflections; temporal facts; research reports | **supported**: the claim-carries-its-evidence pattern; see §6 |

---

## 1. Argument mapping

### 1a. IBIS — **adapt**

- Three node types: issue (question), position (answer), argument (pro or con a position). An
  argument attaches to a position, never to an issue; issues spawn issues [1].
- gIBIS users found the issue/position/argument ontology helpful but wanted "proto-nodes" and
  more node types (ideas, requirements) — cited from Conklin & Begeman via [12] §4.1.2.
- a2kay map: issue = `question` (`kind: tension` when two claims compete); position = `claim` or
  `option` in `question.positions`; argument = `evidence` / `counter_evidence` on that claim.
  IBIS's "argument is itself a claim" case is `depends_on` (claim → claim).
- Gap: none that costs a field. IBIS has no evidence-vs-argument split; a2kay's signal/claim
  split is stricter, and better (see ICD 203 below).

### 1b. Toulmin — **adapt**

- Claim, grounds (data), warrant (the assumption linking grounds to claim, "either implied or
  stated explicitly"), backing (support for the warrant), qualifier ("presumably", "most"),
  rebuttal (exceptions) [2]. **One pass** (a writing-centre page; the book was not read).

| Toulmin | a2kay today | Field worth adding? |
|---|---|---|
| claim | `claim` (title = the sentence) | — |
| grounds / data | `evidence` → signal, source | — |
| warrant | claim body `## Reasoning` | No. Usually implicit; making it a field asks agents to invent one per claim |
| backing | `depends_on` → another claim, when the warrant is itself contestable | No (exists) |
| qualifier | words in the claim title ("for SMB buyers", "usually") | No. A `qualifier` enum would duplicate the title and drift from it |
| rebuttal | `counter_evidence`; body `## Falsifier` | No (exists) |

---

## 2. Intelligence analysis

### 2a. Analysis of Competing Hypotheses — **adapt**

Heuer's eight steps (ch. 8, read in full) [3]:

1. List hypotheses (group brainstorm). 2. List evidence and arguments. 3. Matrix: hypotheses
across, evidence down; judge **diagnosticity**. 4. Refine; drop non-diagnostic items but "save
these items in a separate list as a record". 5. Tentative conclusions — **try to disprove**;
the hypothesis with the fewest inconsistencies is probably most likely. 6. Sensitivity: which few
items, if wrong, flip the conclusion. 7. Report the relative likelihood of **all** hypotheses.
8. Milestones that would show events taking a different course.

- **Diagnosticity is a property of an item relative to a set of hypotheses**, not of the item:
  evidence "consistent with all the hypotheses … may have no diagnostic value" (high
  temperature tells you the patient is ill, not which illness).
- Heuer: analysts find "their judgments are actually based on very few factors".
- Evaluations: no strong empirical evidence that ACH improves accuracy; van Gelder argues it
  flattens subordinate argument [3w]. **One pass** (via the Wikipedia article's citations).

| ACH | a2kay, no new field |
|---|---|
| Hypothesis set | a `question` (`kind: tension`) with `positions: [claim…]`, each claim `status: open` |
| Matrix cell (consistent / inconsistent) | `evidence` / `counter_evidence` on each claim |
| Diagnostic item | **derivable**: a signal that is `evidence` for one position and `counter_evidence` for another; non-diagnostic = `evidence` on every position |
| Step 4 "separate list" | `rejected_evidence` |
| Step 5 disprove first | `status: refuted` requires `counter_evidence` (condition already enforced) |
| Step 6 linchpins | `depends_on` + body `## Falsifier` |
| Step 7 report all hypotheses | the research `## Verdict` names every position and its status |
| Step 8 milestones | claim `expires` + `## Falsifier` |

Verdict: the matrix is the graph read sideways. A **read-side** diagnosticity view (a pack tool or
screen, ADR 0042) costs agents nothing to write. A per-link diagnosticity field would cost a
judgment per (evidence, hypothesis) pair — exactly the "excessive discrete judgments" critique.

### 2b. Structured analytic techniques and ICD 203 — **adopt** (as guidance)

- **Key Assumptions Check** [4]: write the analytic line; list stated and unstated premises;
  challenge each; keep only those that "must be true". Questions asked include "Could the
  assumption have been true in the past but less so now?" → a2kay: an assumption is an open claim
  the conclusion `depends_on`; staleness is `expires`.
- **Quality of Information Check** [4]: store information "according to source type and date,
  with additional notations indicating strengths or weaknesses"; check corroboration of critical
  reporting; flag **recalled** reporting and re-review judgments that rested on it → a2kay: signal
  `date`, `nature`, `strength`; a recalled item is signal `status: withdrawn`, and its dependants
  are `find(backlinks_of=<signal>, edge="evidence")`. Already expressible.
- **ICD 203** [5]: products must "distinguish statements that convey underlying intelligence
  information … from statements that convey assumptions or judgments"; must not combine a
  **confidence level** and a **degree of likelihood** in one statement; confidence rests on "the
  quantity and quality of source material". → **supported**: a2kay's signal (information) vs
  claim (judgment), and ADR 0043 D4 (confidence read from status + evidence strength). A
  likelihood field (7-step scale) is noise for a personal KB: few personal claims are about
  future events with a probability worth stating.

---

## 3. Scientific knowledge graphs

### 3a. Nanopublications — **supported** / **skip** the format

- Three named graphs: assertion ("the main claim"), provenance ("how this came to be"),
  publication info (about the nanopub itself) [6][7].
- a2kay: assertion = claim or signal; provenance = `evidence` / `attributed_to` / planned
  `derived_from`; publication info = server-owned git history (ADR 0040) and the planned
  `recorded_by`. Nothing to add. RDF named graphs buy cross-repository interchange a2kay does not
  need.

### 3b. Micropublications — **adopt** one idea

- A micropublication's Claim is the principal Statement it argues; Statements, Data, Methods
  support or challenge each other in an acyclic graph; Attribution is minimal provenance [8].
- "The minimal representation is a single identified statement, where attribution is attached";
  the maximal one "may be as complex as an entire knowledge base" [8].
- Claims "in the wild" are hedged; the model keeps hedging in natural language rather than a
  modality field [8]. → matches the Toulmin qualifier verdict.
- Motivating failure (Greenberg's citation network, as reported in [8]): a claim cited as fact
  through a chain whose root held "nothing but hypotheses". Defence: claim-level backing, not
  document-level citation. a2kay already links `claim.evidence` to specific signals/sources.
- **Adopt**: a claim may be minimal (title + one `evidence` link) and grow; never require the
  maximal form at write time.

### 3c. SEPIO (as used by ClinGen) — **skip**

- An assertion is not linked to evidence directly; an **EvidenceLine** node mediates, and strength
  is "a property of the EvidenceLine, because it is a property of how much the assessment is used
  in the context of this specific interpretation" [9]. Every element can carry a Contribution
  (who, when, role).
- This is the one real structural mismatch found: a2kay puts `strength` on the item (signal,
  source), not on the link. Moving it to the link means link objects, which is relation option (b)
  in `ontology-relations.md` §2 — already rejected (edge name lost, 2× bytes, no validation).
- Cost of skipping: the same signal cannot be "strong for claim A, weak for claim B". When that
  matters, say it in the claim's `## Reasoning`.

### 3d. ORKG — **skip** (for kinds)

- A paper has ≥1 ResearchContribution, which relates a ResearchProblem to a ResearchMethod and ≥1
  ResearchResult; descriptions are unconstrained statements; the headline feature is a
  state-of-the-art **comparison table** across contributions [10].
- a2kay: problem = research question; method = research `## Approach` / probe `## Method`; result
  = claims. A comparison is a body table in a research or an artifact. A `contribution` kind would
  sit between source and claim with no job of its own.

---

## 4. Note systems

### 4a. Zettelkasten / evergreen notes — **adopt** one rule, **refuted** as a write mandate

- Evergreen notes: atomic, concept-oriented, densely linked, associative over hierarchical [11].
- **Adopt**: a claim's title is the claim, one declarative sentence with its scope ("Postgres FTS
  beats BM25 sidecars under 1M docs"), not a topic ("FTS performance"). Then `find` rows answer
  "what do we know about X" without a read.
- **Refuted** as "every finding becomes an atomic note": see 4b field data and E.

### 4b. Discourse graphs — **supported**; strongest evidence for E

- Base node types: Question, Claim, Evidence, Source; relations: Evidence INFORMS Question,
  Evidence SUPPORTS / OPPOSES Claim, Claim SupportedBy Claim [12]. For primary research they added
  HYP / CON (claim analogs), RES (evidence analog), ISS. This is a2kay's question / claim / signal /
  source almost one to one; their EVD ≈ a2kay signal (a result in context: figure, methods,
  "muscle beta actin was used").
- Authoring is **incremental formalization**: mark a passage as a node like highlighting, elaborate
  later; up-front schemas "can interfere with the very work they are meant to support" [12] §4.1.2.
- Field data [12] (section "The Possibilities and Limits of Incremental Formalization"): users created ~1.4k nodes in their first year (4 users who shared exports);
  60% of active users called the node menu core. But **explicit relations were sparse** — users
  indented one node under another and left the relation to convention.
- Lesson for a2kay: nodes get made; typed links do not, unless the write path makes them cheap.
  Keep the epistemic vocabulary to the four pairs in `ontology-relations.md` §3. Containment (a
  claim filed under a research) is a2kay's "indentation" and already carries meaning for free.

### 4c. Tana supertags, Roam/Logseq block refs — **skip**

- A supertag "turn[s] a node into a typed object with a template of fields"; tags can extend
  tags [13]. a2kay kinds with `fields`, `guidance` and pack `extends` are the same thing.
- Block references (address a sub-page block by id) — **one pass**, docs not fetched. a2kay's
  answer is the decompose-on-reference rule: a passage that gets referenced becomes an entity.

---

## 5. Decision records — **adopt** (already)

- Nygard: Title, Context ("forces at play", "value-neutral"), Decision, Status, Consequences; a
  reversed ADR stays, marked superseded with a link to its replacement [14]. No evidence links.
- MADR: Context and Problem Statement, Decision Drivers, Considered Options, Decision Outcome,
  Consequences, optional Pros and Cons per option, Confirmation, More Information ("links to
  related decisions") [15]. Evidence is prose and links.
- Y-statement: "In the context of …, facing …, we decided for … and neglected …, to achieve …,
  accepting …" [16] (**one pass**; a2kay already uses it).
- a2kay decision already does better than both: `based_on` (renamed `evidence` in
  `ontology-relations.md` §2.1) → **claims**, `chooses`/`refuses` → options. Rule: a decision cites
  the claims it rests on, never "research R" as a whole. A claim can be refuted later and the
  decision's dependants found by backlink; a research cannot be refuted.

---

## 6. What an agent needs in one call

The question: "what do we know about X, how sure, based on what".

| System | What it stores | How a later reader gets "based on what" |
|---|---|---|
| Generative Agents [20] | memory stream; reflections written back into it | each reflection carries the ids it came from: "… (because of 1, 2, 8, 15)" |
| Zep / Graphiti [21] | episodes (raw, non-lossy) → entities and fact edges with validity intervals | episode ↔ fact indices both ways, so a fact "can be traced to [its] sources for citation"; a contradicted fact is invalidated, not deleted |
| A-MEM [22] | Zettelkasten-style notes: content, context, keywords, tags, links; new notes **rewrite** old ones ("memory evolution") | links by similarity; no evidence typing |
| Anthropic multi-agent research [17] | lead agent saves its plan to memory; subagents write artifacts to external storage and pass references | a CitationAgent adds citations **after** the report is written |
| OpenAI deep research [18] | report with citations | OpenAI says it may struggle to tell authoritative information from rumours and is weak at confidence calibration. **One pass** (launch page returned 403; via press coverage) |
| Elicit [19] | per-paper extraction columns, each value with a supporting quote | sentence-level citations. **One pass** (secondary pages) |
| Consensus Meter [23] | yes / no / possibly per paper over the top ~20 results | quotes shown; but "each claim counts the same … regardless if it comes from a meta-analysis or an n = 1 case report", and scope mismatches (paediatric evidence for an adult question) slip through |

Findings:

- **Supported**: the reusable unit is a statement that carries its own evidence references
  (Generative Agents, Zep, micropublications, discourse graphs). a2kay's claim with
  `evidence` / `counter_evidence` is that unit.
- **Post-hoc citation is weaker** than claim-level evidence: Anthropic's CitationAgent and deep
  research attach sources to prose after the fact. a2kay should not copy the "write report, cite
  later" shape into the vault.
- **Overwrite-in-place memory (A-MEM evolution) conflicts** with a2kay's append-only claim
  `## Trail` and `superseded_by`. Skip; Zep's invalidate-don't-delete is the model a2kay already
  follows (`status: refuted|retired`, `superseded_by`).
- **Consensus shows the two concepts a vote-count loses**: evidence quality (a2kay: `strength`)
  and scope (a2kay: nothing structured — see C).

What a2kay returns today (code read: `services/entity_view.py`, `wire/models.py`, glossary
"summary"):

- `read(research)` → body lead + outline, up to 20 link rows. **Children are not rows**:
  containment shows only as a count; the claims need `find(parent=research)`.
- `find` rows show the kind's `summary:` fields. **`claim` declares no `summary:`**, so a
  `find(kind="claim", text=X)` row shows the title and a snippet but not the status. Same for
  `question`, `option`, `probe`.
- So "what do we know about X, how sure" is **two calls** today (find, then read each claim), and
  "how sure" is invisible in the first.

---

## Recommendations

### A. A research end to end; where the verdict lives

```
research  (title = the question; status: plain string today, default open)
  body: ## Verdict   ← first section: one paragraph + a wikilink to each key claim and its status in words
        ## Question · ## Why now · ## Approach · ## Findings (narrative, links to claims)
  children (contained_in):
    signal   dated, attributed observations; evidence → source | call | artifact
    claim    title = one scoped sentence; status open|supported|contested|refuted|retired;
             evidence / counter_evidence → signals, sources; depends_on → assumption claims
    question only a sub-question that blocks, is asked of someone, or a tension (positions = claims)
    probe    only when a test is run with outcomes written first
  outbound: none of its own (ontology-relations §3)
  later:    a project's decision cites the claims (evidence), not the research
```

- **Recommend: the verdict lives in two places with two jobs, and neither is a decision.**
  - Truth-bearing: each **claim's status**. That is what decisions, other researches and `find`
    use.
  - Reader-facing: the research's **`## Verdict` body section, first**, as
    `ontology-relations.md` §4.2 already rules. Each key claim is a wikilink in it, so
    `read(research)` should return the claims as `mention` rows in one call. **Untested**: the
    indexer emits a mention edge per body wikilink (`graph_indexer.py:487`) and `link_rows` skips
    only `contained_in`, but no run checked a wikilink to a child.
  - A **decision** only when the research ended in a choice; then it is a child of whoever acts
    (usually the project) and cites the claims.
- **Tradeoff**: the summary paragraph can drift from claim statuses. Mitigation is read-side: a
  check that flags a `## Verdict` linking a claim that is now refuted or retired.
- **Finding — inconsistency**: kernel and k-pack `research.yml` still declare a `verdict` string
  field, while `ontology-relations.md` §4.2 moves it to the body. Pick one; this doc recommends the
  body (one place, returned by `read`, no length limit). Not fixed here.
- **Finding — cheap win**: add `summary: [status]` to `claim` (and `question`, `option`, `probe`).
  Zero write cost; `find` rows then answer "how sure" without a read.
- **Finding — overlap**: the glossary calls a probe "a spike, an experiment, a research wave".
  "Research wave" blurs probe vs research; suggest "a research step" or drop the phrase.

### B. The research question: entity or body section?

- **Recommend: body section, and the research title is the question.** Mint a `question` child
  only for a sub-question that blocks, must be asked of someone, or is a tension between claims
  (decompose only on reference).
- Why: `question.kind` is required and limited to `blocking | request | tension` — a research's
  driving question is none of these. `question.answered_by` accepts `decision | probe | signal`,
  not `research` or `claim`. Making the research question an entity needs an enum value, a new
  link target and a 1:1 question↔research pairing that doubles every research.
- **Tradeoff**: `find(kind="question")` does not list research questions. Use
  `find(kind="research", where={"status": "open"})` (`research.status` is a plain string; a class
  match like `@open` needs an enum with `classes:`) for "what are we still asking".

### C. Missing concepts — add or skip

Rule applied: a field earns its place only if an agent can fill it reliably at write time **and** a
reader filters or computes on it. Anything only read as prose stays prose.

| Concept | Source | Verdict | Where it goes |
|---|---|---|---|
| Confidence | ICD 203, Toulmin qualifier | **skip** field (ADR 0043 D4 stands, **supported** by ICD 203) | derived: status + evidence `strength`; expose via `summary: [status]` |
| Likelihood (probability scale) | ICD 203 | **skip** | prose when it matters |
| Warrant | Toulmin | **skip** field | claim `## Reasoning` (exists) |
| Qualifier | Toulmin, micropubs | **skip** field | in the claim title sentence |
| Scope / context ("holds for whom, when") | Consensus failure, ClinGen context | **adapt**: guidance, not a field | title names the scope; `about` links the subject (exists). A `scope` string would duplicate the title |
| Diagnosticity | ACH | **skip** field; **adopt** read-side | a tool/screen computes it from `evidence`/`counter_evidence` across a tension's `positions` |
| Key assumptions / linchpins | Primer, ICD 203 | **adopt** guidance | open claims the conclusion `depends_on` (exists) |
| Indicators / milestones | ACH step 8, Primer | **skip** field | `expires` + `## Falsifier` (exist) |
| Source quality | QoI check | **supported** (exists) | `strength` on signal/source; `status: withdrawn` for recalled items |
| Evidence-line strength | SEPIO | **skip** | needs link objects (rejected option b) |
| Method | micropubs, ORKG | **skip** kind | research `## Approach`, probe `## Method` |
| Comparison table | ORKG | **skip** kind | body table |
| Validity interval | Zep | **supported** (exists) | `expires`, `superseded_by`, git history |

Net schema change: **one line per kind (`summary: [status]`), zero new fields, two guidance
sentences** (claim title = one scoped sentence; key assumptions are `depends_on` claims).

### D. Separate pack or kernel?

- **Recommend: the kinds stay in the kernel.** Kernel `pack.yml` already lists signal, claim,
  question, option, probe, decision, research and project; projects use the same children. A
  separate pack would make every project depend on a "research" pack, and ADR 0042 forbids a pack
  editing core kinds — so the shared kinds cannot leave the kernel without breaking that rule.
- **Method goes in an optional pack later** (ADR 0042 "a pack ships a solution"): an ACH matrix
  screen, a diagnosticity tool, a verdict-drift check, a research skill. Tools and screens over
  kernel kinds; no new kinds.
- **Tradeoff**: every vault carries the epistemic kinds in agent context even if unused (ADR 0043
  accepted this cost).

### E. The 177 body-text researches

- **Recommend: leave the bodies; apply the model to new research; lift on reference.**
  1. One mechanical pass (already planned, `ontology-relations.md` §4.2/§5): `verdict` key and
     existing `## Verdict` → first body section.
  2. When a new research, project or decision needs a finding from an old research, the agent
     mints that one claim (status, `evidence` → the old research's sources/signals) under the old
     research and links to it. Decompose only on reference (glossary, ADR 0043).
  3. Optional, bounded: researches already cited by a decision or project (backlinks) get their
     cited findings lifted first. Only these have a reader waiting.
- Why:
  - Minting claims nobody links to breaks ADR 0043's own rule (an entity needs an inbound link or
    its own status).
  - Discourse-graph field data [12]: nodes were made, relations were not. A bulk pass would mint
    hundreds of claims with weak or missing `evidence` — the citation-distortion failure
    micropublications warn about [8], at scale.
  - ADR 0043 dry runs: the first v2 set gave a median of 2 and a mean of 6 entities per K file;
    decompose-on-reference brought it to 1 and 2.1.
- **Tradeoff**: old findings stay invisible to `find(kind="claim")` until referenced; `find(text=…)`
  over research bodies still reaches them. Accept: old research is read for context, not
  reasoned over claim by claim.

---

## References

1. Kunz, W., Rittel, H. (1970). *Issues as Elements of Information Systems*. Summary and element
   rules: https://en.wikipedia.org/wiki/Issue-based_information_system (original not fetched).
2. Toulmin, S. (1958). *The Uses of Argument*. Element summary:
   https://owl.purdue.edu/owl/general_writing/academic_writing/historical_perspectives_on_argumentation/toulmin_argument.html — one pass.
3. Heuer, R. J. (1999). *Psychology of Intelligence Analysis*, ch. 8.
   https://www.cia.gov/resources/csi/static/Pyschology-of-Intelligence-Analysis.pdf
   [3w] Evaluations and critiques (Thomason 2010; van Gelder 2008; Jones & Silberzahn 2013) via
   https://en.wikipedia.org/wiki/Analysis_of_competing_hypotheses — one pass.
4. US Government (2009). *A Tradecraft Primer: Structured Analytic Techniques*.
   https://www.cia.gov/resources/csi/static/955180a45afe3f5013772c313b16face/Tradecraft-Primer-apr09.pdf
5. ODNI. *ICD 203: Analytic Standards*. https://www.dni.gov/files/documents/ICD/ICD-203.pdf
6. Nanopublication Guidelines (working draft). https://nanopub.net/guidelines/working_draft/
7. Groth, P., Gibson, A., Velterop, J. (2010). The anatomy of a nanopublication. *Information
   Services & Use* 30. https://www.doi.org/10.3233/ISU-2010-0613 (abstract only).
8. Clark, T., Ciccarese, P., Goble, C. (2014). Micropublications. *J. Biomedical Semantics* 5:28.
   https://pmc.ncbi.nlm.nih.gov/articles/PMC4530550/
9. SEPIO: https://obofoundry.org/ontology/sepio ; ClinGen interpretation model:
   https://dataexchange.clinicalgenome.org/interpretation/deeper_dive.html
10. Jaradeh, M. Y. et al. (2019). Open Research Knowledge Graph. K-CAP.
    https://arxiv.org/abs/1901.10816
11. Matuschak, A. Evergreen notes. https://notes.andymatuschak.org/Evergreen_notes
12. Chan, J. et al. (2024). Steps Towards an Infrastructure for Scholarly Synthesis.
    https://arxiv.org/abs/2407.20666
13. Tana. Supertags. https://outliner.tana.inc/learn/features/supertags
14. Nygard, M. (2011). Documenting Architecture Decisions.
    https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions
15. MADR. https://adr.github.io/madr/
16. Zimmermann, O. Y-statements. https://medium.com/@docsoc/y-statements-10eb07b5a177 — one pass.
17. Anthropic (2025). How we built our multi-agent research system.
    https://www.anthropic.com/engineering/multi-agent-research-system
18. OpenAI (2025). Introducing deep research. https://openai.com/index/introducing-deep-research/
    (403 on fetch; limitations quoted via press coverage) — one pass.
19. Elicit. Systematic reviews. https://support.elicit.com/en/articles/7927169 (not fetched;
    secondary pages) — one pass.
20. Park, J. S. et al. (2023). Generative Agents. https://arxiv.org/abs/2304.03442
21. Rasmussen, P. et al. (2025). Zep: A Temporal Knowledge Graph Architecture for Agent Memory.
    https://arxiv.org/abs/2501.13956
22. Xu, W. et al. (2025; first author per arXiv listing, one pass). A-MEM: Agentic Memory for LLM Agents. https://arxiv.org/abs/2502.12110
23. Consensus. Introducing the Consensus Meter.
    https://consensus.app/home/blog/introducing-the-consensus-meter/

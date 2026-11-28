# Org-mode track 5: why people praise org mode, and what is actually evidenced

Scope: eight hypotheses (plus three added) for why Emacs org mode inspires devotion; stated vs measured reasons; abandonment; a2kay design goals.
Method: web search 2026-11-20. Tags: `[V]` = page or abstract read this session; `[U]` = from memory or a search summary, not verified.
Scale (as track 4): **strong** / **mixed** / **weak** / **folk**. Added column "kind": **stated** (people say it) vs **measured** (someone observed behaviour).

## Headline

- Almost all org evidence is **stated** and comes from **survivors**: people who stayed, wrote a blog, answered a survey found via r/emacs and HN.
- The only **measured** PIM evidence (Whittaker, Bergman) says nothing about org itself. It supports two org traits: deferred structure, and structure that is cheap to add.
- Nobody has measured org vs any other tool. No retention data exists. Org-specific claims are folk-grade, whatever their popularity.

## The evidence base, and its holes

| Source | What it gives | Limit |
|---|---|---|
| Emacs survey 2022, ~6,500 responses `[V]` https://emacsconf.org/2022/talks/survey | Scale; org growing since 2020; ~1/3 write prose in Emacs | No org share in the talk; recruited via HN and r/emacs; ~96% male; speaker: "more engaged with the community subset". Survivors only |
| Org user survey 2017 (Wiles, preliminary) `[V]` https://lists.gnu.org/archive/html/emacs-orgmode/2017-01/msg00141.html | 56% use tags, 70% src blocks, 75% keep org in git; top barrier "lack of emacs expertise"; mobile and calendar integration recurring pain; respondents promote org but doubt others can get its benefits | Google Form, flawed by author's own admission, no n stated, mailing-list audience |
| Org 2008 and 2013 customization surveys `[U]` https://orgmode.org/worg/org-survey.html | Config-feature counts | Counts features, not reasons |
| Dominik, Org manual history `[V]` https://orgmode.org/manual/History-and-Acknowledgments.html | Started 2003 from frustration with Outline mode UI (too many key commands to fold and unfold). Goals quoted: "a new, outline-based, plain text mode with innovative and intuitive editing features, and to incorporate project planning functionality directly into a notes file" | One author's origin story, not why users stay |
| Whittaker et al., CHI 2011 `[V]` https://research.ibm.com/publications/am-i-wasting-my-time-organizing-email-a-study-of-email-refinding | 345 users, >85k refinding actions: folders did not improve retrieval success; search and threading did | Email, not notes |
| Bergman et al., ACM TOIS 2008 `[V via search]` https://dblp.uni-trier.de/rec/journals/tois/BergmanBNGW08.html | Users estimate navigation for 56-68% of file retrievals, search 4-15%; better search barely shifted it | Self-estimated, files not notes |
| Jones, *Keeping Found Things Found* (2007) `[U]` | Re-finding is the core PIM problem; filing decisions are costly and rarely revisited | Book synthesis |
| Norton, Mochon, Ariely, JCP 2012 `[V]` https://dash.harvard.edu/handle/1/12136084 | Labour raises valuation, only if the task is completed; vanishes when unfinished or destroyed; works without customization | Lego and origami, not software |
| IKEA meta-analysis, ~55 studies, d ~0.57 `[U]` (secondary sources only, journal disputed) https://siliconcanals.com/n-people-who-cant-throw-out-the-crooked-shelf-they-built-themselves-arent-sentimental-fifty-five-studies-covering-5454-people-found-that-building-a-thing-quietly-rewrites/ | Effect is robust in general | Verify the primary paper before citing |
| Sarstedt, Neubert, Barth 2017 `[V via search]` | Conceptual replication; psychological ownership as mechanism | Same domain limit |

## Hypothesis table

| # | Hypothesis | Verdict | Evidence | Kind | Best source | a2kay design goal (measurable) |
|---|---|---|---|---|---|---|
| 1 | Structure comes later (progressive formalization) | **Confirmed, refined** | mixed-strong (indirect) | stated plus measured proxy | Whittaker 2011 | Capture with zero required fields; type, tags, dates addable later. Goal: capture a note in <=5 s and 1 action with no type chosen; a later "promote to typed entity" step keeps the text and is <=3 clicks |
| 2 | One place for everything | **Refined**: it is one *format* and one *capture path*, not one place | weak | stated | Dominik quote (notes plus planning in one file); Obsidian forum account of missing mixed notes and tasks https://forum.obsidian.md/t/why-did-you-choose-obsidian-instead-of-emacs/17030 | One capture endpoint for note, task, link. Goal: >=90% of owner items enter through a single inbox, measured by entry route in the vault |
| 3 | Plain-text durability and vendor-free trust | **Confirmed as a stated driver; real, but a trust signal, not a daily benefit** | weak-mixed | stated | Wiles: org "fundamentally gives me control over my own data"; 75% of respondents use git `[V]` | a2kay already does this. Goal: vault readable and editable with no a2kay running; a round-trip test (edit file by hand, reindex, no data lost) in the gate. Never claim it as a UX benefit |
| 4 | Speed and keyboard flow | **Confirmed for capture and for cycling state; confounded by the editor** | weak | stated | Dominik's founding irritation was UI (keystrokes to fold) `[V]`; LWN comment: time log and reminder "with a single keystroke" `[U]` | Web UI: keyboard-first. Goals: capture shortcut to saved <=5 s p50; status change <=2 keystrokes; no mouse needed for the 10 commonest actions; typing latency <100 ms |
| 5 | Querying your own data (agenda) | **Confirmed as top stated delight; uncorrelated with survival** | weak | stated | Kapfer: the agenda itself became the problem (see abandonment) | Saved queries as first-class (agenda-like views via MCP `find`). Goal: a daily view built from one saved query, rendered in <1 s; an owner can write a new query in <60 s |
| 6 | Ownership and malleability (IKEA effect, SDT) | **Refined: IKEA needs completed effort**; likely real, cuts both ways | mixed for IKEA, unproven for software | stated plus lab | Norton 2012 `[V]` | Do not copy "make the user assemble it". Goal: first-run setup finishes in <=10 min with a working vault (completion rate >=95% in dogfood), because unfinished builds do not produce attachment |
| 7 | Geek identity and community | **Likely real, unmeasured** | folk | stated | Wiles: respondents promote org but doubt others can benefit; LWN: org drew more people to Emacs than any feature in a decade `[U]` | Not copyable by a web UI. Build only shareable config and recipes (e.g. exportable saved views). No metric |
| 8 | Sunk cost and lock-in as hidden driver | **Plausible, never tested; no evidence either way** | folk | n/a | Arkes and Blumer 1985 `[U]`; accounts of giving up converting notes between org and Markdown `[V via search]` | Counter-goal: export to plain Markdown and back, <=5 min, zero loss, tested in the gate. Lock-in should never be a retention mechanism |
| 9 (added) | Emacs as host: org is a gateway, the platform is the product | **Refined**: much loyalty is to Emacs, not org; org is hard to leave because exports and mobile are weak | weak | stated | LWN comment above; Org survey: Emacs expertise is the top barrier `[V]` | Human UI must not require learning an editor. Goal: a new human editor completes capture, edit, search with no docs in <=10 min (usability test, n>=5) |
| 10 (added) | Opportunistic access: write now, find by search | **Supported by measurement, but conflicts with Bergman** | mixed | measured | Whittaker 2011 vs Bergman 2008 `[V]` | Both paths: fast full-text and graph search, plus stable browsable places. Goal: re-find a known item in <=15 s via either route; log which route wins |
| 11 (added) | Version control and diffability (75% in git) | **Confirmed, unusual for notes** | weak | stated | Wiles survey `[V]` | Vault is a git repo; web edits are one clean commit per save, human-readable diff |

## Hypothesis detail

### 1. Structure comes later
- Measured: Whittaker found that building folder structure up front did not improve retrieval success, and search did better `[V]`. That is the strongest data point for "structure later", and it is about email.
- Org mechanism: a headline is the whole minimum (`* text`); TODO state, tags, properties, dates are bolted on later. Dominik's own goal was "notes file plus project planning in it" `[V]`.
- Harsh: no study shows org users get better outcomes from this. Bergman cuts the other way: people still navigate folders for 56-68% of retrievals `[V via search]`, so "no structure ever" is not what users do. Refine: defer structure, but keep places for it.
- Counter-evidence from org itself: Kapfer's task list grew past usability because everything stayed unstructured and unscheduled `[V]` (below).

### 2. One place for everything
- Stated by many; no test. One Obsidian-forum leaver missed "mixing notes and tasks", which supports the claim, but that is one person `[V via search]`.
- Refine: the draw is one capture habit and one syntax, not one app. a2kay's typed entities cover the data; the open work is one capture route for humans.

### 3. Durability and trust
- 75% of Org-survey respondents keep org files in git `[V]`. That is behaviour, not opinion, and shows people act on the trust.
- Also the cheap hypothesis: a stated reason that costs nothing to say. Not measured against feature value.
- Note: org is vendor-free but not tool-free. Plain text in org syntax is only readable in practice through Emacs; leavers report conversion pain `[V via search]`.

### 4. Speed and keyboard flow
- Dominik's origin story is a keystroke-count complaint `[V]`. Strongest first-hand motive in the dataset.
- No timing study exists. The "speed" is mostly in-editor (no context switch from the code editor), which a web UI cannot replicate.
- Measurable proxy: capture latency. Set the goal, measure it, do not borrow org's reputation.

### 5. The agenda
- Most-praised feature in blogs; also the failure point. Kapfer scheduled everything, never rescheduled, then the daily list was "far too long" `[V]`. Query power makes lists easy to grow and hard to prune.
- Align with track 4 (weekly review is folk as ritual). Goal: a view should be safe to ignore; stale items drop out by rule, not by user discipline.

### 6. Ownership, malleability, IKEA, SDT
- IKEA effect is real in the lab; core condition: **completed** effort `[V]`. Org users who finish a setup attach to it; users who quit mid-config feel nothing. Survivorship hides the second group.
- SDT (autonomy, competence, relatedness) `[U]`: plausible fit for autonomy (own config) and competence (mastery), no org study.
- Risk: building a tool that demands assembly selects for the people who enjoy assembly. Track 4 lever 8 (tinkering trap) covers the downside. Evidence of tinkering as procrastination is anecdotal `[V via search]` (e.g. https://pookleblinky.github.io/tags/orgmode.html).

### 7. Geek identity and community
- Stated: org "draws people into Emacs" `[U]`; respondents recommend it while doubting others can benefit `[V]`. That is an identity marker, not a product claim.
- No measure. Do not design for it.

### 8. Sunk cost and lock-in
- Untested for org. Mechanism is plausible (years of notes plus custom elisp). Observed behaviour: some people keep old notes in the old tool and start new ones elsewhere rather than convert `[V via search]`, which is a lock-in symptom.
- Distinguish: lock-in keeps users; a2kay should keep them by value only.

## Abandonment stories (found, with reasons)

| Account | Reason for leaving or failing | Type |
|---|---|---|
| Kapfer 2022 https://mmk2410.org/2022/02/14/why-i-failed-using-org-mode-for-tasks `[V]` | Scheduled everything, never rescheduled; list too long; small tasks stopped being captured; moved to Todoist; plans to retry org after reading GTD | Self-blame, config and process |
| Wozniak 2021 https://wozniak.ca/journal/2021/12-30.html `[V]` | Publishing workable but extending org is "a massive pain", parsing API a hack, backward-compat breakage | Extension, not daily use |
| Obsidian-forum leaver https://forum.obsidian.md/t/why-did-you-choose-obsidian-instead-of-emacs/17030 `[V via search]` | No good iOS support; tools very task-oriented, not note-oriented; Obsidian learned in minutes | Mobile, onboarding |
| Org 2017 survey `[V]` | Barrier: lack of Emacs expertise; pain: mobile and calendar integration | Aggregate, from stayers |
| Config tinkering, yak shaving https://pookleblinky.github.io/tags/orgmode.html `[V via search]` | Deliberately minimal config to avoid the rabbit hole | Avoidance |

- Leaver themes: (a) mobile, (b) onboarding cost, (c) lists that grew unmanageable, (d) extension pain. None is "org was bad at its job".
- No source found with a count of abandoners. Task-app abandonment in general: no rigorous study turned up, only opinion and a vendor-cited, unreliable 41% figure `[V via search]`. Treat abandonment base rates as unknown.
- Survivorship: leavers write less; those who return write "back to org" posts (e.g. Kapfer plans to). Expect a bias toward happy-ending stories on both sides.

## Stated vs measured

| Reason people give | Stated | Measured | Gap |
|---|---|---|---|
| "I own my data" | many | 75% use git `[V]` | Small; behaviour matches |
| "Fast" | many | none | Total |
| "Agenda is powerful" | many | none; one counter-case `[V]` | Total |
| "Structure when I want it" | many | indirect (Whittaker) | Large; transfer from email unproven |
| "I love it because I built it" | implied | lab IKEA effect only | Software transfer untested |
| "Everyone should use it" | respondents recommend | respondents doubt others can benefit `[V]` | Admits the fit is narrow |

## Conclusions

### Real and buildable
- **Deferred structure.** Capture first, type later. Measure capture time and promote-to-entity steps.
- **Plain-file trust.** a2kay already has it; add the round-trip test and a one-click git diff view.
- **Keyboard-first capture.** Measure p50 capture time; make it a release gate.
- **Saved queries that are safe to ignore.** Agenda power without Kapfer's overflow: auto-expire, rule-based pruning.
- **One capture path** for notes, tasks, links.
- **Both retrieval routes**: search and browse (Whittaker vs Bergman); log which one wins.
- **Mobile-capable web UI**: the leavers' top complaint.
- **Finish-the-build onboarding**: working vault in <=10 min, since only completed effort creates attachment.

### Survivorship or lock-in (refuse to copy)
- Praising the learning curve ("it's worth it"): survivors say it; leavers left (onboarding was a stated top barrier).
- Elisp-style total configurability as a virtue: breeds tinkering and extension pain.
- Format that only one tool reads well (conversion pain, kept-old-notes behaviour).
- "Everything in one file/place" literally: it is the mechanism of the overgrown agenda.
- Geek-identity as a growth driver: no evidence, wrong audience for a web UI.
- Sunk cost as retention: do not engineer it.

### Open questions
- What share of org adopters quit in year one? Not measured anywhere found. Could a2kay owner dogfood logs substitute (capture counts per week)?
- Is deferred structure actually better for notes, or only for email (Whittaker)? Needs an a2kay-specific test: typed-at-capture vs typed-later, measured by later re-find success.
- Does a built-by-you tool create attachment in software (IKEA transfer), or does it create maintenance burden (tinkering trap)? Both are plausible; neither is tested.
- Verify the primary source for the 2025 IKEA meta-analysis (journal and d) before any citation.
- Emacs survey 2020/2022 raw data may give an org share (not found in the talk page; emacssurvey.org/2022 returned 404). Worth a direct pull if a number is needed.

# Org-mode track 4: psychology of why geeky organizing systems stick or fail

Scope: levers behind Emacs org mode, GTD, Zettelkasten, bullet journal, spaced repetition; one product mechanic per lever for a2kay's web UI.
Method: web search 2026-11-20. Each claim is tagged `[V]` (abstract or source seen this session) or `[U]` (from memory, not re-verified).
Evidence scale: **strong** = RCTs or meta-analyses that hold up; **mixed** = real effect, shaky size or replication; **weak** = few or indirect studies; **folk** = practitioner lore, no real test.

## Summary table

| # | Lever | Evidence | Verdict for a2kay |
|---|---|---|---|
| 1 | Zeigarnik "open loops nag you" | **Folk** (memory effect failed to replicate) | Do not cite it as justification |
| 1b | Plan-making closes the loop | **Mixed** (one lab, small studies) | Build capture + "next action" prompt |
| 2 | Zero-friction capture | **Weak/folk** direct; strong indirectly (friction research) | Build, but justify on design grounds |
| 3 | Weekly review | **Folk** as a ritual; strong for its parts (monitoring, planning) | Build as a pull-based digest, not a ritual |
| 4 | Habit repeaters, streaks | **Mixed** (habit formation); streaks **weak** | Repeaters yes, streaks no |
| 5 | Commitment devices (Beeminder) | **Mixed** (money contracts work in some RCTs), Beeminder itself untested | Opt-in only, user-authored |
| 6 | Folding, progressive disclosure | **Mixed** (HCI heuristic, thin hard data) | Build, cheap |
| 7 | Clocking and observer effect | **Mixed** | Passive timestamps only; no timers |
| 8 | Productivity porn, tinkering trap | **Folk** | Design against it: strong defaults, small config surface |
| 9 | Collector's fallacy | **Folk** (Zettelkasten community term) | Build a "processed vs hoarded" ratio the owner can ignore |
| 10 | Spaced repetition | **Strong** for recall; weak for "knowledge work" transfer | Build only for items the owner opts in |

## 1. Open loops and the Zeigarnik effect

- **Claim:** Unfinished tasks stay active in memory and nag until done. GTD ("mind like water") rests on this.
- **What replication says:**
  - 2025 meta-analysis (Ghibellini & Meier, Palgrave Communications): **no overall memory advantage for interrupted tasks**; there IS a general tendency to resume them (the Ovsiankina effect). `[V]` https://ideas.repec.org/a/pal/palcom/v12y2025i1d10.1057_s41599-025-05000-w.html
  - The effect is moderated by ego-involvement and motive strength (Atkinson reframing); Van Bergen 1968 is the classic failed replication. `[V via the search summary]`
  - Verdict: the famous waiter story and "unfinished tasks are remembered better" is **folk**. A resumption urge is real; a memory advantage is not.
- **What survives:** Masicampo & Baumeister 2011 (JPSP): unfulfilled goals produced intrusive thoughts and worse anagram performance, and **making a specific plan removed the effect**. https://pubmed.ncbi.nlm.nih.gov/21688924/ `[V]`
  - Caveat: the plan reduced intrusions but not reported anxiety `[V via a secondary summary]`. Small lab samples from one group; I know of no large independent replication `[U]`.
- **Evidence:** the Zeigarnik memory effect is folk; plan-making closing the loop is mixed.
- **Mechanic (a2kay):**
  - On capture of an entity with no next action, ask one optional question: "what is the next step?", stored as a field. Do not nag; the prompt shows once.
  - The inbox shows count and age, never red badges.
- **Refuse:** "unfinished tasks are haunting you" copy. It is a false claim and a guilt lever.

## 2. Zero-friction capture

- **Mechanism:** every extra step before saving lowers the chance the thought is saved at all. Org-capture, a bullet journal's one-line rapid log, and Zettelkasten fleeting notes all rely on this.
- **Evidence:** no direct study of capture tools that I found. Indirect support from friction and effort research in HCI `[U]`. The capture-then-process split itself is **folk** (GTD book, Allen 2001).
- **Real risk:** capture that is too easy produces the collector's fallacy (section 9). Friction at capture is one half; processing is the half people skip.
- **Mechanic:**
  - Global shortcut opens a single text box; Enter saves; the agent or a later pass types and links it. Zero required fields.
  - Capture lands in `inbox` state, visible in the agent's MCP view too, so agents can triage for the owner.
  - Measure time from shortcut to saved; budget under 2 seconds.

## 3. Weekly review

- **Mechanism:** a scheduled sweep for stale items rebuilds trust in the system. Allen calls it the critical success factor of GTD.
- **Evidence:** the ritual as a whole is **folk**: I found no RCT of the GTD weekly review `[U]`. Its parts have support:
  - Progress monitoring helps goal attainment: Harkin et al. 2016, Psych Bulletin, 138 studies, N=19,951, d+ = 0.40; stronger when progress is recorded physically or made public. https://eprints.whiterose.ac.uk/87431/ `[V]`
  - Implementation intentions ("when X, I will Y"): Gollwitzer & Sheeran 2006, 94 tests, d = .65 over goal intentions alone. https://www.socmot.uni-konstanz.de/publications/implementation-intentions-and-goal-achievement-meta-analysis-effects-and-processes `[V]`. Self-reported outcomes dominate; treat the size as an upper bound `[U]`.
- **Failure mode:** the review becomes a chore, gets skipped once, and the system decays. Skipping is the common death of GTD `[folk]`.
- **Mechanic:**
  - Agent-prepared review: a generated list of stale items, orphan notes, and "waiting for" items past their date. The human only decides (keep / drop / snooze) with one keypress per item.
  - No schedule enforcement. If the owner skips three weeks, the next review shows a merged list, not three overdue reviews.
  - Make the sweep useful on any day, not only on a ritual day.

## 4. Habit repeaters and streaks

- **Org mode:** `.+1d`-style repeaters and `STYLE: habit` consistency graphs.
- **Habit formation evidence:**
  - Lally et al. 2010: 96 people, 84 days; automaticity rose with repetition; **one missed day did not materially hurt**. The "66 days" is a median of a modeled plateau from a subset (39 people) and the range was 18 to 254 days. Treat "66 days" as folk. `[V via secondary summary]` https://www.ucl.ac.uk/news/2009/aug/how-long-does-it-take-form-habit
  - Very inconsistent performers did not form habits `[V]`.
- **Streaks:**
  - Mechanism claimed: loss aversion and sunk cost keep the user coming back.
  - Evidence: I found no solid causal study showing streaks improve long-term outcomes or retention net of harm `[V: search returned nothing]`. Company claims (Duolingo etc.) are marketing, not independent evidence.
  - Backfire is plausible and described as the "what-the-hell effect" (Polivy and Herman, dieting) `[U]`: one break and the goal is abandoned. Lally's finding that one miss is harmless directly contradicts the streak's all-or-nothing framing.
  - Evidence: **weak / folk** for benefit; harm is mechanistically plausible, direct evidence for software streaks not verified.
- **Mechanic:**
  - Recurrence (repeating tasks and review reminders) is plain data: a repeater field with fixed-date vs after-completion modes (org's `+1w` vs `.+1w` vs `++1w`) and a completion log.
  - Show **rolling consistency** ("5 of last 7") rather than a streak count. A miss lowers the figure slightly and never resets it to zero.
- **Refuse:** streak counters, "you will lose your streak" notices, streak-freeze purchases.

## 5. Commitment devices (Beeminder)

- **Mechanism:** pre-commit with a cost for failure (a money pledge, a public promise), so the present self cannot defect later. Beeminder uses a "bright red line" and escalating pledges.
- **Evidence:**
  - Money-backed contracts have some RCT support, e.g. in smoking cessation (Halpern et al., NEJM 2015: reward-based programs beat usual care; deposit-based had lower uptake) `[U, not re-fetched]`. Search summary said deposit-contract effects are driven by who accepts them `[V via secondary summary]`.
  - A 2019 StickK analysis found financial commitment beat social commitment `[V via search listing]`: https://ic.kaist.ac.kr/files/papers/lee2019commitment.pdf. Observational.
  - Beeminder itself: no peer-reviewed efficacy study found. The "60 points more likely" figure circulates on the EA forum and I could not trace it. Treat as unverified.
  - Selection problem: the people who sign contracts already want to change.
  - Evidence: **mixed** (contracts work when chosen); the Beeminder product is **untested**.
- **Mechanic:** none with money. Candidate: "promise" field, user-authored, e.g. "I will triage the inbox below 20 by Friday". It is reported back to the owner, not to anyone else. No penalty beyond the visible miss.
- **Refuse:** penalties, public shaming, auto-reset of anything.

## 6. Folding and progressive disclosure

- **Mechanism:** org's TAB-cycle outline lets you see structure first, details on demand. Reduces visible items and so the load of scanning.
- **Evidence:**
  - Progressive disclosure is a standard HCI heuristic (Nielsen) `[U]`; strong practitioner consensus, but few controlled studies of outline folding specifically `[U]`.
  - Cognitive load theory (Sweller) supports reducing extraneous load, but it is a learning-materials theory with contested measurement `[U]`.
  - Evidence: **mixed**. Folding hides things too; hidden items are forgotten (out of sight, out of mind), which cuts against the open-loop goal.
- **Mechanic:**
  - Entity pages: frontmatter fields collapsed to a summary line; body sections foldable; the fold state remembered per user and entity.
  - Lists show title + next action; expand on click or `Tab`.
  - Keyboard parity: `Tab` folds, `Shift+Tab` folds all.
  - A fold must never hide a due or overdue item: surface those in the summary line.

## 7. Clocking and the observer effect

- **Mechanism:** `org-clock` records time spent per task. Measuring changes behavior (reactivity).
- **Evidence:**
  - Self-monitoring changes behavior: Harkin 2016 above. `[V]`
  - Interruptions: Mark, Gudith, Klocke 2008 CHI: interrupted people work faster and report more stress. Gallup interview figure "23 minutes 15 seconds to resume" is widely repeated; it is a field observation, not a law. https://www.ics.uci.edu/~gmark/chi08-mark.pdf `[V via search summary]`
  - Hawthorne effect as a clean finding is itself shaky `[U]`. Do not lean on it.
  - Whether clocking helps or distorts productivity in knowledge work: no strong study found. **Weak.**
- **Mechanic:**
  - Passive only: record "last touched" and edit sessions from file mtime and UI events; show "time spent this week" per entity, hidden by default.
  - No start/stop timers by default (a timer forces a decision per task switch and many people drop it).
- **Refuse:** timers that nag, idle-time prompts, time-based scoring, any hours-per-day target.

## 8. Productivity porn and the tinkering trap

- **Mechanism:** configuring the system feels like progress and gives a dopamine-like reward without doing the work. Org users and Obsidian users both known for it.
- **Evidence:** **folk**. Plenty of essays; I know of no study. Related, more solid: choice overload is **mixed** (a meta-analysis found a mean effect near zero with high variance, Scheibehenne et al. 2010 `[U]`).
- **Mechanic (design stance, not a feature):**
  - Opinionated defaults; one theme; a small set of views.
  - Customization lives in files (YAML ontology), where the cost is visible and versioned, not in a settings maze.
  - A "start here" view that works on empty data.
- **Refuse:** a plugin marketplace, theme store, or dashboard builder in v1.

## 9. The collector's fallacy

- **Mechanism:** saving feels like learning. Term from the Zettelkasten community (Christian Tietze, zettelkasten.de) `[U]`.
- **Evidence:** **folk**, but it has a respectable relative: the generation and testing effects. Dunlosky et al. 2013 rated highlighting and rereading low-utility and practice testing high-utility. https://www.psychologicalscience.org/news/releases/which-study-strategies-make-the-grade.html `[V via summary]`. That supports "processing beats collecting"; it is evidence about students and test performance, not about personal knowledge bases.
- **Mechanic:**
  - Show a quiet ratio: items captured vs items linked, rewritten, or acted on in the last 30 days. Private, never gamified.
  - Agents can propose a link or a one-line own-words summary for an unlinked note. The human accepts or discards.
  - Zero enforced behavior.
- **Refuse:** scores, levels, badges, a "knowledge points" total.

## 10. Spaced repetition

- **Mechanism:** reviewing items at growing intervals beats massing; retrieving beats rereading.
- **Evidence (strong for recall):**
  - Cepeda et al. 2006 meta-analysis: 839 assessments, 317 experiments, 184 articles; spacing beats massing, and the best gap grows with the retention interval. https://pubmed.ncbi.nlm.nih.gov/16719566/ `[V]`
  - Dunlosky 2013: practice testing and distributed practice are the two highest-rated techniques. `[V]`
  - Limits: mostly verbal recall of lab material; transfer to understanding or to "my notes" is weak `[U]`. Expanding vs equal intervals: no clear winner (Cepeda) `[V]`.
  - Adherence is the real failure: reviews pile up after a missed week and the deck gets abandoned `[folk, but the common experience]`.
- **Mechanic:**
  - Opt-in per entity: "remember this" turns a claim or definition into a question card with a due date.
  - Daily load capped (e.g. 10 cards); after a gap, overdue cards are rescheduled, never shown as a backlog count.
  - Algorithm: use an off-the-shelf scheduler (FSRS) `[U]` rather than inventing one; check the shelf first (project rule).

## Ranked shortlist

### Build (in order)

1. **Frictionless capture to inbox** (section 2): one shortcut, one box, no fields. Cheapest, biggest effect on whether the system is used at all.
2. **Agent-prepared review digest** (3): stale, orphaned, and waiting items; one key per decision; skipping never accumulates debt. a2kay is unusual here: the agent can do the sweep, the human only judges.
3. **Next-action prompt at capture or triage** (1b): the one lever with a direct experiment behind it (Masicampo & Baumeister).
4. **Folding with due-item surfacing** (6): cheap, familiar to org users.
5. **Rolling consistency for repeaters** (4): recurrence and a completion log, no resets.
6. **Link or summarize prompts from the agent** (9): turns collecting into processing.
7. **Opt-in spaced repetition** (10): strongest evidence of the list, but narrow in scope; only after the above.
8. **Passive "last touched" and weekly time view** (7): low risk, hidden by default.

### Refuse

| Mechanic | Why |
|---|---|
| Streak counters, streak-loss warnings, streak freezes | No causal evidence of benefit; the what-the-hell backfire is plausible; Lally 2010 says one miss is harmless |
| Guilt copy ("unfinished tasks haunt you") | Built on the Zeigarnik memory claim that failed replication (Ghibellini & Meier 2025) |
| Overdue red badges and ever-growing backlog counts | Backlog shame is the main reason people abandon GTD and SRS tools `[folk]` |
| Money or social penalties | Selection effects; even when they work they work on volunteers; not a fit for a personal tool |
| Gamification points, levels, badges | Rewards the saving, not the thinking (collector's fallacy) |
| Timers and idle-time prompts | Reactivity; forced decisions at each task switch |
| Variable-reward notifications and push re-engagement | Dark pattern; owner wants "sticky" through value, not compulsion |
| Customization sprawl (marketplace, theme store) | Feeds the tinkering trap |

## Caveats

- This file is from one search pass. Items tagged `[U]` (Halpern NEJM 2015, Polivy and Herman what-the-hell effect, Scheibehenne choice overload, Nielsen progressive disclosure, Hawthorne critique, FSRS) were not re-fetched; check before citing.
- No source found for Beeminder efficacy; the "60 points" figure is untraced.
- "Sticky" is not itself evidence of benefit: the same levers that make a tool sticky (streaks, variable rewards) make it harmful. Rank by whether the owner still would want the mechanic after a month away.

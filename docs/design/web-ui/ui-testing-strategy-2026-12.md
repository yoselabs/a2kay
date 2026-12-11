# Web UI testing strategy (2026-12-11)

Status: proposal for the owner. Inputs: the browser pass (22 defects, 1154 tests green), ADR 0047, 0067, 0098-0100,
`docs/agents/testing.md`, `frontend/tests/`. "untested" = read in docs, not run here.

## 0. Decision

| | |
|---|---|
| Keep | happy-dom scenarios and units in `just check` for logic, wiring, a11y-tree queries |
| Add (1) | One seeded **UI vault** built by one backend tool, shared by everything below |
| Add (2) | A **real-browser lane**: Playwright (node, in `frontend/`) against the committed `frontend/dist` served by a real a2kay on the UI vault. Asserts computed style and geometry, not pixels |
| Add (3) | `just a11y`: axe-core over every route x theme x state of the UI vault, on demand, report to a gitignored folder |
| Add (4) | `just ui-review`: agent screenshot and keyboard loop with `ab`, on demand |
| Fixtures | Stay for error, hang and refusal states. Every *successful* reply is **recorded from the real server** by the seeder, committed, gate-checked |
| Refuse | Vitest browser mode, screenshot-diff tools, a11y in the gate, size budgets |

**First ticket: T1 (§7)**, the UI vault seeder plus `just a11y` over the four main routes. It is what the owner asked for, and every later lane reuses it.

## 1. Which layer catches which of the 22 defects

Classification of RESULT.md (counts of defect numbers):

| class | defects | n | caught by |
|---|---|---|---|
| CSS/layout, needs real layout or computed style (overflow, weight, focus ring, stretch, hyphens, padding, sticky gap, headings and lists reset) | 1 4 5 10 11 13 14 15 17 | 9 | browser lane probes |
| Static shell (`index.html` head) | 16 | 1 | unit on `dist/index.html` (no browser) |
| Wire drift: the page read a reply shape the server does not send | 2 3 | 2 | recorded replies, plus 3 live-server smoke scenarios |
| Semantic or server (`graph_activity` counts `due`, withheld stub, UTC day) | 6 7 8 12 | 4 | 6: unit with `TZ` set; 7, 8, 12: seen in the browser lane's seeded vault, then pinned as backend scenarios (owner: "along the way") |
| Not built yet / spec gaps | 9 18 19 20 21 22 | 6 | no test layer; tickets |

So 12 of 22 (class 1-3) are invisible to happy-dom by construction; 9 of those are pure layout.

| layer | good for | cannot | cost | verdict |
|---|---|---|---|---|
| Unit (pure `lib/`, parsers, mutator) | logic, edge cases, generated-keys test | anything visual | ms | ✅ keep |
| happy-dom page scenarios (vitest-cucumber, 5 features, 80 scenarios) | wiring, states (error, hang, refusal that a real server will not produce on demand), role/label queries | layout, computed style, focus rings, real CSS cascade (Tailwind preflight), scroll geometry | seconds for all | ✅ keep, stop adding layout assertions here |
| Vitest browser mode, `@vitest/browser-playwright` ([vitest.dev/guide/browser](https://vitest.dev/guide/browser/), 2026-12-11) | real layout inside the vitest runner | still stubs `fetch` (drift stays); second runner beside happy-dom; browsers must be installed; 26 files to port or two parallel suites | install of Chromium, headless by default in CI | ❌ now. Revisit if a component needs layout tests with no server (§8) |
| Playwright e2e on real server, node, in `frontend/` | defects 1-5, 10-17 and wire drift in one lane | does not replace state scenarios | server start ~1-2 s (browser-pass `serve.log`: listening 1 s after start), each probe ~1 s; untested as a lane | ✅ add |
| Screenshot diff: Playwright `toHaveScreenshot` ([playwright.dev/docs/test-snapshots](https://playwright.dev/docs/test-snapshots), 2026-12-11), Vitest `toMatchScreenshot` ([visual-regression-testing](https://vitest.dev/guide/browser/visual-regression-testing), 2026-12-11) | "something changed" | docs state baselines are per OS and browser and drift with host, headless mode, hardware; Vitest advises Docker or CI to make them. a2kay has no CI (ADR 0079); a diff does not say *what* is wrong | baseline churn on every UI change | ❌. ADR 0047 refused approval snapshots for the same reason: an agent re-approves a diff it did not read |
| Argos, Chromatic (hosted) | team review of diffs | cloud service, private repo, one owner, an account and cost per screenshot (pricing untested) | recurring | ❌ no reviewer exists to use it |
| Agent screenshot review with `ab` against the mockups | judging "does it look like the design" (defects 13, 22 class) | not deterministic | tokens, on demand | ✅ as `just ui-review`, never a gate |

## 2. Where the real-browser lane lives

| question | answer | why |
|---|---|---|
| Backend `tests/usecases/owner` (pytest-bdd + Python Playwright) or `frontend/tests/browser` (node Playwright)? | **frontend**, node `@playwright/test` | ADR 0047 says highest level that observes the behaviour; the behaviour is the page, and ADR 0098/0099 give the frontend its own tests. Python Playwright would add a second driver, and axe's official integration is node (`@axe-core/playwright`, [playwright.dev/docs/accessibility-testing](https://playwright.dev/docs/accessibility-testing), 2026-12-11). One Playwright, not two |
| Who owns seeding? | **backend**: `backend/tools/contract/ui_vault.py`, beside `contract.py` | it knows the verbs; the frontend must not learn to create entities. It promotes the browser-pass `seed.py`, but in-process (CLI subprocess per create was slow) |
| How does node get a server? | Playwright `webServer` runs `uv run --project backend python backend/tools/contract/ui_vault.py --serve --port 0`; the tool seeds a vault under `tmp`, serves it with `A2KAY_FAKE_MODELS` (ADR 0067), prints the URL | no models loaded, no shared state, fresh per run |
| Gherkin or plain Playwright specs? | Plain `*.spec.ts` for probes (a probe is a rule, not an actor goal); a Gherkin scenario only for a goal ("the owner reads a project and its children") | ADR 0047: single-call rules are unit-shaped |
| Time and the 3.5 s rule | One server for the run, each probe ~1 s, the run ~15-30 s (untested). Tagged slow with the reason "real browser, real server". The Python `slow` mechanism (`testing.md`: `check` runs the slow tests of a suite whose key changed; `check-all` always) is python-only today: the node module needs a step, T2 checks how | the rule is per test, not per lane |
| Browser install | `playwright install chromium` in `just install` (pinned `@playwright/test` in `package.json`, browsers cached per version). Using system Chrome by `channel: "chrome"` would skip the download: untested | gate has no container, local only |

Probe set (computed style and geometry, deterministic; each names its defect):

| probe | assert | defect |
|---|---|---|
| no sideways scroll | `documentElement.scrollWidth <= innerWidth` on project entity with long fence and unbroken word, at 1440 and 390 | 1 |
| body markup | `.par h2` weight and size differ from body, `ul` has markers, `pre` scrolls (`scrollWidth > clientWidth`, `overflow-x:auto`) | 4 |
| heading weight | `h1.pg`, `h2.sec`, error-tile heading `fontWeight >= 700` | 5, 13 |
| focus ring | every Tab stop on Overview: `outline-width >= 2px`, colour equals `--acc` | 10 |
| field panel | `dl.spec` height within 1.5x its content height | 11 |
| no hyphenation | `hyphens` computed `manual` on `.par` | 14 |
| sticky nav | nothing visible in the gap above the nav when scrolled (element at point 4,4 is the nav) | 17 |
| head | `dist/index.html` has a blocking theme script before the module (unit, no browser) | 16 |

## 3. The fixtures question

Finding that changes the question: `contract/samples/*.json` are **already real replies** from a throwaway server
(`backend/tools/contract/contract.py`, checked by the `generated-contract` step). The drift is in the **hand-written**
layer on top: `tests/steps/entity.ts` (170 lines of named entities spread over `entity_read`, a `find` that answers by edge)
and the per-scenario `answer()` calls. Defects 2 and 3 came from there, and the valibot schema accepted them because `type` is optional.

| situation | stub or real | rule |
|---|---|---|
| Hook and mutator unit tests, generated-keys test (`shared/api/*`) | stub, against `contract/samples` | ✅ right as is: they test our code against the contract |
| Page scenario for a **state a healthy server will not show on demand**: error, refusal, hang, retry, slow, empty | stub (`refuseOnce`, `hang`) | ✅ the state is the subject, the body of a success is not |
| Page scenario whose subject is **what a successful reply makes the page show** (rows, stamps, links, margins, linked-from) | **recorded real reply**, never hand-built | ❌ for an invented object: it must come from the seeder's recording |
| Same, but the real vault is needed to prove the *request* is accepted (defect 3: wrong `edge`) | **live server** | 3 smoke scenarios in the browser lane: kind list stamps, contains kinds, linked-from for a person |

Mechanism, so it cannot drift:

1. `ui_vault.py` seeds named entities (the existing names: `task`, `meeting`, `decision`, `person`, `restricted`, `private`, `project with N children`).
2. `contract.py` gains a `ui` set: it reads each named entity and each `find`/`graph_*` call the pages make through the seeded server and writes `contract/samples/ui/<name>.json` (steadied by the existing `_steady`: ids, timestamps).
3. New `[[tool.blueprint.gate.generated]]` entry `ui-samples` (same shape as `contract`): regenerate into temp, fail on difference. A backend verb change that alters a reply fails the gate until the sample is regenerated, and the changed sample then fails any page test whose assertion depended on it. That is the drift alarm.
4. `steps/entity.ts` `FIXTURES` loads `samples/ui/<name>.json`; a scenario may override a field only through a helper that refuses keys no recorded reply of that verb carries (a guard test over all `answer()` calls: invented `type` fails at once).

Blast radius (counted from `frontend/tests`, 26 test files, 5 features, 80 scenarios):

| option | files touched | scenarios touched | verdict |
|---|---|---|---|
| A. keep all stubs, add the key-subset guard only | 2 (`steps/server.ts`, one new guard test) | 0 | partial: stops invented keys, not invented *shapes* |
| B. recorded replies for success fixtures, stubs for states (proposed) | `steps/entity.ts`, `steps/server.ts`, `contract.py`, `ui_vault.py`, `pyproject.toml`, `entity.test.tsx` (`FIXTURES` use, 4 sites), `kind-list.test.tsx` (4), `overview.test.tsx` (6) = ~8 | entity 39 (about the named-entity ones, ~25 by the 4+6 `answer` sites, rest use the base sample), kind-list 13, overview 13; palette 10 and shell 5 untouched: ≤65 re-pointed, assertions unchanged except where a recording shows the truth is different (that is the point) | ✅ |
| C. every page scenario against a live server | all 5 features, 80 scenarios | 80 | ❌ error, hang and refusal states cannot be made on demand on a real server; ~80 browser probes at 1 s each plus restarts; the happy-dom speed is lost for no new coverage |

## 4. The accessibility checkup (`just a11y`)

| item | decision |
|---|---|
| Target | WCAG 2.2 level AA. Why: current W3C Recommendation; AA is the level legal frameworks (EN 301 549, ADA case law) and most guidance name; W3C itself says AAA cannot be met site-wide. 2.2 adds rules that hit this UI: focus not obscured (sticky nav, defect 17), target size 24 px (the 53x7 pulse squares), focus appearance. Verified here: only the tag names (below); the legal claims are general knowledge, untested |
| Tool | `@axe-core/playwright` `AxeBuilder`, tags `wcag2a wcag2aa wcag21a wcag21aa wcag22aa best-practice` (tag names from the Playwright page; `wcag22aa` not on it: untested, check at T1). Reuses the Playwright from §2 |
| Rejected | Lighthouse CI (a2kay is a local single-page app; its score adds perf noise, runs axe underneath); pa11y (puppeteer, a third browser driver); `vitest-axe` (runs in happy-dom, where colour contrast and layout rules cannot work); Playwright ARIA snapshots (good for tree regression, not a WCAG audit; may join the lane later as a `toMatchAriaSnapshot` for the shell) |
| Honest limit | Playwright's page gives no coverage figure; axe finds only the mechanical share. Deque's figure of roughly half of issues is from memory, untested. Hence the manual list below |
| Target server | The UI vault of §2, throwaway, fake models. Never the owner's vault |
| Command | `just a11y` runs `pnpm --dir frontend exec playwright test --project=a11y`; `just a11y --route entity` narrows. Not in `check`, not in `check-all` |
| Matrix | routes x themes x viewport x state, below. Theme set by `localStorage a2kay-theme`; reduced motion on; viewports 1440x900 and 390x844 |
| Output | `frontend/test-results/a11y/report.md` (gitignored): one table per page state, plus `report.json` (full axe results) and a PNG per violating node. The recipe prints the path and the counts, never the body |
| Exit code | 1 when any critical or serious finding exists, so an agent sees it; nothing consumes it |

Severity mapping (axe `impact` to the browser-pass scale):

| axe impact or result | report | meaning |
|---|---|---|
| critical | P1 | blocks a user (missing name on a control, no keyboard path) |
| serious | P2 | contrast below AA, missing label, focus lost |
| moderate | P3 | structure and best practice (landmark, heading order) |
| minor | P3 | |
| `incomplete` (axe cannot decide, e.g. contrast over a gradient) | `check` | goes to the manual list, never counted as pass |
| `passes` | not listed | only counted |

State matrix (each in light and dark; the last three in dark only if the first pass is clean):

| route | states |
|---|---|
| Overview | filled; all seven blocks failing (page.route abort) |
| Kind list | `source` (130 rows, virtualised); empty kind; kind not found |
| Entity | project with fence, list, margins and 8 children; person with linked-from; private (withheld stub); entity not found; linked-from failing |
| Palette | all sections (the contrast table is the source of truth for the Harbor palette) |
| Shell | search focused, `/` pressed, skip link focused |

Manual keyboard checklist for an agent with `ab` (`just ui-review` prints it and starts the vault; the agent drives `ab scratch --mode desktop`, which already sets reduced motion):

| # | check | pass |
|---|---|---|
| 1 | first Tab | skip link visible with a ring; Enter moves focus to `main` (matched design in the pass) |
| 2 | `/` | focuses search; Esc blurs; `/` typed inside an input types a slash |
| 3 | Tab through Overview | order equals reading order; every stop has a visible 2 px ring (defect 10 class); no trap; the 371 pulse squares do not each cost a Tab (roving or one stop) |
| 4 | focus not obscured | scroll a long entity, Tab onward: focus is never under the sticky nav (WCAG 2.2) |
| 5 | virtualised kind list | keyboard can reach row 100; a row link is a real `a` |
| 6 | contrast, both themes | Palette page table: body, muted, link, chip, status and kind accents on `--bg` and `--sheet` >= 4.5:1 text, 3:1 UI components. axe checks what it can; `incomplete` items are measured by hand |
| 7 | reduced motion | no transition longer than 200 ms with `prefers-reduced-motion: reduce` |
| 8 | 200% zoom and 320 px width | no sideways scroll except inside a code block (reflow) |
| 9 | errors | a failed block announces itself (`role="alert"` or live region) and Retry is focusable |

Out of scope: screen reader runs (VoiceOver), AAA, Safari and Firefox rendering, a11y of user-written markdown (a body with no heading order is the author's), time-based media (none), print.

## 5. What runs where

| step | cost | `just check` (per commit, receipts) | `just check-all` | on demand |
|---|---|---|---|---|
| happy-dom scenarios, units, recorded-sample guard, `ui-samples` generated check, `index.html` head unit | seconds | ✅ | ✅ | |
| Browser lane probes (§2) | ~15-30 s, untested | ❌ at first, ✅ when promoted (rule below) | ✅ | `just ui-browser` |
| `just a11y` | ~1-2 min, untested | ❌ owner: not every time | ❌ | ✅ |
| `just ui-review` (agent loop) | tokens | ❌ | ❌ | ✅ |
| Screenshot diff | | not built | | |

Promotion rule for the browser lane into `check`: it runs through the receipt model (key = `frontend/dist`, `frontend/tests/browser`, `backend/tools/contract`, seed inputs), so it re-runs only when those change; promote when 20 consecutive local runs show no flake and the lane stays under 45 s. If it flakes once, quarantine it to `check-all` and fix the wait, not the threshold. The full gate is already ~5 min; the lane must not move that by more than 10%.

## 6. Verdicts

| option | verdict | reason it fails or wins |
|---|---|---|
| Vitest browser mode for all component tests | ❌ | keeps stubbed `fetch`; two runners; 26 files; the missed defects are page-level, not component-level |
| Visual regression in the gate | ❌ | per-OS baselines, no CI, diff does not name the defect, owner would re-approve blindly (ADR 0047) |
| Hosted visual review | ❌ | no second reviewer, cost, private repo |
| Live server for every scenario | ❌ | cannot produce errors, hangs, refusals on demand; slows 80 scenarios |
| Recorded replies + `ui-samples` gate step | ✅ | the existing contract mechanism, one more output; drift fails the gate |
| Playwright computed-style probes on a seeded real server | ✅ | each probe maps to a numbered defect; deterministic; no baselines |
| axe-core on demand + manual list | ✅ | does the mechanical half cheaply, hands the rest to a checklist |
| Size budgets | ❌ | owner declined |
| Semantic backend bugs tested systematically from the UI | ❌ | owner: along the way; they get a backend scenario when seen |

## 7. Tickets (dependency order)

| # | ticket | acceptance | blocked by |
|---|---|---|---|
| **T1** | **UI vault seeder + `just a11y` (first, one day)** | `backend/tools/contract/ui_vault.py --serve` seeds ~150 entities (the browser-pass set: 130 sources, 9 tasks with due dates, project with fence and list, people with wikilinks, one private, one doc) in-process, serves with fake models, prints URL, deterministic ids. `@playwright/test` and `@axe-core/playwright` pinned in `frontend/package.json`, `playwright install chromium` in `just install`. `just a11y` covers Overview, kind `source`, project entity, entity not found in light and dark at 1440; writes `frontend/test-results/a11y/report.md` with the P1/P2/P3 mapping; folder gitignored; `just check` still green and does not run it. The first report is attached to the bead | none |
| T2 | Browser lane, layout probes | `frontend/tests/browser/*.spec.ts` with the §2 probes, written first and red on today's `dist` for defects 1, 4, 5, 10, 11, 14; `just ui-browser`; wall time measured and recorded in the bead; recipe or blueprint step wired into `check-all`; if blueprint has no node slow step, an ADR line says how | T1 |
| T3 | Defect fixes to turn T2 green | one bead per defect cluster, each probe green, `dist` rebuilt (`frontend::build-check`) | T2 |
| T4 | Recorded UI samples | `contract.py` writes `contract/samples/ui/*`; generated step `ui-samples` in `pyproject.toml`; `steps/entity.ts` `FIXTURES` loads them; guard test: no `answer()` key absent from every recorded reply of that verb; planting `type` in a fixture fails the gate (plant, see it fail, remove). 65 or fewer scenarios re-pointed, all green | T1 |
| T5 | Live-server smoke scenarios | 3 scenarios in the lane (kind list stamps from `ref`, mixed-kind Contains, person Linked from with no error tile); red against the pre-fix code of defects 2 and 3 (check out the commit before the fix once) | T1, T2 |
| T6 | Timezone and future-day unit | `TZ=Europe/Istanbul` test that a write at 23:50 UTC buckets to the owner's day; days after today are clamped (defects 6, 7 client side) | none |
| T7 | `just ui-review` | recipe starts the vault, prints the URL and the §4 checklist and the screenshot list (routes x themes) for an `ab` agent; no pass/fail | T1 |
| T8 | A11y extension | add Palette, error states, private, mobile 390, reduced motion; fold 2.2 target-size results into the report | T1 |
| T9 | Promote the lane | apply the §5 rule; edit `docs/agents/testing.md` and `gate.md` | T2, 20 runs |

## 8. What would change my mind

| signal | change |
|---|---|
| The node lane flakes more than once in 20 runs on waits that cannot be made explicit | move the probes to Vitest browser mode (same Playwright underneath; one runner) |
| A component with layout logic and no server need (virtualised table row geometry) keeps regressing | adopt Vitest browser mode for that one folder only |
| a2kay gets CI or a second contributor | screenshot baselines in a fixed Docker image become viable; Argos or Chromatic become worth a look (prices untested) |
| T1's first report finds few issues beyond what the probes cover | drop the matrix, keep the manual list |
| `playwright install` or the Chromium cache is a problem on the Mac | `channel: "chrome"` with system Chrome (untested) |
| Seeded vault takes over 5 s in-process | seed once, copy the vault folder per run (a recipe step) |
| The owner wants a11y more often | add the Overview-only axe pass to `check-all`, nothing more |

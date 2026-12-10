# UI scenario phrases

Every `.feature` under `frontend/tests/features/` is written from this list, verbatim. A missing phrase is proposed here, never coined inline in a feature.

Rules:

- A new phrase goes in with two uses (two scenarios, or one Scenario Outline with two Examples), or is marked `pending-second-use` with the bead that adds the second.
- A phrase appears at most once per scenario (the library refuses a repeat). Regex phrases do not work: use `{string}` / `{int}`.
- A shared step is registered with `Step`, not `When`/`Then`: the library matches the keyword type, so a `When` step misses its `And` use.
- One `.feature` per goal, `@spec:ui-<page>` tag first, and a same-named `.test.tsx` beside it. Shared phrases live in `steps/<topic>.tsx` (`defineSteps`) and each test file imports them.
- Names are fictional (`kind-a`, `Harbor migration`); no real data (AGENTS.md).

Conventions:

- The actor is `the owner`.
- `opens` is a fresh page load: modules reset, localStorage kept (`steps/world.tsx`). `World` holds per-scenario memory.
- Server data is faked at `fetch`, answering from `contract/samples`; no network.

| phrase                                                    | kind       | implemented in                                           | uses                                                                         |
| --------------------------------------------------------- | ---------- | -------------------------------------------------------- | ---------------------------------------------------------------------------- |
| the owner opens the palette                               | Given      | features/palette.test.tsx                                | 4 (Background)                                                               |
| the owner opens the palette again                         | When/And   | features/palette.test.tsx                                | 3                                                                            |
| the owner switches to the dark theme                      | Step       | steps/theme.tsx                                          | 3                                                                            |
| the owner switches to the light theme                     | Step       | steps/theme.tsx                                          | 2                                                                            |
| the page is dark                                          | Step       | steps/theme.tsx                                          | 2                                                                            |
| the page is light                                         | Step       | steps/theme.tsx                                          | 2                                                                            |
| the stamp of {string} reads {string}                      | Then       | features/palette.test.tsx                                | 1, pending-second-use (first page that shows a stamp)                        |
| the stamp and the name of {string} share one hue          | And        | features/palette.test.tsx                                | 1, pending-second-use                                                        |
| the stamp of {string} has the hue it had before           | Then       | features/palette.test.tsx                                | 1, pending-second-use                                                        |
| the status {string} has the {string} shape                | Then       | features/palette.test.tsx                                | 8 (two outlines: presets, free labels)                                       |
| the value labelled {string} reads {string}                | Then       | features/palette.test.tsx                                | 8 (one outline)                                                              |
| the markdown sample shows {string} as plain text          | Then       | features/palette.test.tsx                                | 2 (one outline)                                                              |
| the markdown sample links {string} to {string}            | Then       | features/palette.test.tsx                                | 2 (one outline)                                                              |
| the markdown sample has no link named {string}            | Then       | features/palette.test.tsx                                | 2 (one outline)                                                              |
| the owner opens the page {string}                         | Given/When | features/page-shell.test.tsx, features/overview.test.tsx | 9 + 14 (a path under `/ui/`)                                                 |
| the bar links to {string}                                 | Then/And   | features/page-shell.test.tsx                             | 5                                                                            |
| the owner follows the bar link {string}                   | When       | features/page-shell.test.tsx                             | 2 (one outline)                                                              |
| the bar marks {string} as the current page                | Then       | features/page-shell.test.tsx                             | 2 (one outline)                                                              |
| the owner presses {string}                                | When/And   | features/page-shell.test.tsx                             | 3 (a key name: `/`, `Escape`)                                                |
| the search box is {string}                                | Then       | features/page-shell.test.tsx                             | 2 (`focused`, `not focused`)                                                 |
| the page says {string}                                    | Then/And   | features/page-shell.test.tsx, features/overview.test.tsx | 2 + 2 (a level-1 heading)                                                    |
| today is {string}                                         | Given      | features/overview.test.tsx                               | 11 (Background; a day `YYYY-MM-DD`: only `Date` is faked)                    |
| the server answers from the contract samples              | And        | features/overview.test.tsx                               | 11 (Background; `steps/server.ts` answers each verb from `contract/samples`) |
| the server refuses {string} once with {string}            | Given      | features/overview.test.tsx                               | 3 (a verb, then the error code: `bad_request`, `vault_locked`)               |
| the server never answers {string}                         | Given      | features/overview.test.tsx                               | 4 (one outline; the call stays pending)                                      |
| the server holds {int} recent writes                      | Given      | features/overview.test.tsx                               | 4 (the contract sample's rows, repeated; honours `limit`)                    |
| the server reports {int} warnings and {int} broken links  | Given      | features/overview.test.tsx                               | 2 (one outline; the `admin_problems` sample, counts changed)                 |
| the vault holds {int} entities                            | Given      | features/overview.test.tsx                               | 2 (one outline; 0 also empties activity and recent)                          |
| the activity also holds {int} quiet days and one busy day | Given      | features/overview.test.tsx                               | 3 (the `graph_activity` sample plus days)                                    |
| the kind tiles read {string}                              | Then/And   | features/overview.test.tsx                               | 3 (names, comma separated, in tile order)                                    |
| the empty kinds are folded into {string}                  | Then/And   | features/overview.test.tsx                               | 3 (the disclosure's summary)                                                 |
| the tile of {string} says {string}                        | Then       | features/overview.test.tsx                               | 2 (one outline: count, group, shape, last write)                             |
| the tile of {string} links to {string}                    | And        | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the pulse strip has {int} lit squares                     | Then       | features/overview.test.tsx                               | 3                                                                            |
| the square for {string} has the hue of {string}           | And        | features/overview.test.tsx                               | 3                                                                            |
| the square for {string} is marked {string}                | And        | features/overview.test.tsx                               | 4 (`high` or `normal`)                                                       |
| the owner points at the square for {string}               | And        | features/overview.test.tsx                               | 2 (one outline; hover, which focus also reads)                               |
| the strip reads {string}                                  | Then       | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the recent table shows {int} rows                         | Then       | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the page asked for {int} recent writes                    | And        | features/overview.test.tsx                               | 2 (one outline; the `limit` it sent)                                         |
| the page has no link {string}                             | And        | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the row {string} is marked {string}                       | Then       | features/overview.test.tsx                               | 2 (one outline: `new`, `changed`)                                            |
| the row {string} is of the kind {string}                  | And        | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the row {string} links to {string}                        | And        | features/overview.test.tsx                               | 2 (one outline)                                                              |
| there is no problem banner                                | Then       | features/overview.test.tsx                               | 2 (healthy vault; one outline)                                               |
| the problem banner says {string}                          | Then       | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the problem {string} has the {string} shape               | Then/And   | features/overview.test.tsx                               | 8                                                                            |
| the problem {string} reads {string}                       | And        | features/overview.test.tsx                               | 3                                                                            |
| the doctor has not been read                              | And        | features/overview.test.tsx                               | 3                                                                            |
| the owner opens the findings                              | When       | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the findings list shows {int} rows                        | Then       | features/overview.test.tsx                               | 2 (one outline)                                                              |
| the page shows {string}                                   | Then       | features/overview.test.tsx                               | 6 (a text anywhere on the page)                                              |
| the page does not show {string}                           | Then/And   | features/overview.test.tsx                               | 5                                                                            |
| the owner presses Retry in the block {string}             | When       | features/overview.test.tsx                               | 2 (one outline; a section's name)                                            |
| the block {string} shows a placeholder                    | Then       | features/overview.test.tsx                               | 4 (one outline)                                                              |

An outline's phrases are written out inside the outline (with `<variable>` in the text): the library compares the keyword type for a
predefined step there, so a shared `Step` does not match in an outline.

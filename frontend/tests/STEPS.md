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

| phrase                                           | kind     | implemented in               | uses                                                  |
| ------------------------------------------------ | -------- | ---------------------------- | ----------------------------------------------------- |
| the owner opens the palette                      | Given    | features/palette.test.tsx    | 4 (Background)                                        |
| the owner opens the palette again                | When/And | features/palette.test.tsx    | 3                                                     |
| the owner switches to the dark theme             | Step     | steps/theme.tsx              | 3                                                     |
| the owner switches to the light theme            | Step     | steps/theme.tsx              | 2                                                     |
| the page is dark                                 | Step     | steps/theme.tsx              | 2                                                     |
| the page is light                                | Step     | steps/theme.tsx              | 2                                                     |
| the stamp of {string} reads {string}             | Then     | features/palette.test.tsx    | 1, pending-second-use (first page that shows a stamp) |
| the stamp and the name of {string} share one hue | And      | features/palette.test.tsx    | 1, pending-second-use                                 |
| the stamp of {string} has the hue it had before  | Then     | features/palette.test.tsx    | 1, pending-second-use                                 |
| the status {string} has the {string} shape       | Then     | features/palette.test.tsx    | 8 (two outlines: presets, free labels)                |
| the value labelled {string} reads {string}       | Then     | features/palette.test.tsx    | 8 (one outline)                                       |
| the markdown sample shows {string} as plain text | Then     | features/palette.test.tsx    | 2 (one outline)                                       |
| the markdown sample links {string} to {string}   | Then     | features/palette.test.tsx    | 2 (one outline)                                       |
| the markdown sample has no link named {string}   | Then     | features/palette.test.tsx    | 2 (one outline)                                       |
| the owner opens the page {string}                | Given    | features/page-shell.test.tsx | 9 (a path under `/ui/`)                               |
| the bar links to {string}                        | Then/And | features/page-shell.test.tsx | 5                                                     |
| the owner follows the bar link {string}          | When     | features/page-shell.test.tsx | 2 (one outline)                                       |
| the bar marks {string} as the current page       | Then     | features/page-shell.test.tsx | 2 (one outline)                                       |
| the owner presses {string}                       | When/And | features/page-shell.test.tsx | 3 (a key name: `/`, `Escape`)                         |
| the search box is {string}                       | Then     | features/page-shell.test.tsx | 2 (`focused`, `not focused`)                          |
| the page says {string}                           | Then     | features/page-shell.test.tsx | 2 (one outline; a level-1 heading)                    |

An outline's phrases are written out inside the outline (with `<variable>` in the text): the library compares the keyword type for a
predefined step there, so a shared `Step` does not match in an outline.

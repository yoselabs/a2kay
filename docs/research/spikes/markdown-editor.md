> Findings of a spike branch deleted on 2026-10-10; its code is not kept. Paths below refer to that branch.

# Spike: in-browser body editor (2026-10-04)

Question: for a future body editor with no general JS build step, which wins —
(a) CodeMirror 6 source editor + preview, (b) Milkdown WYSIWYG, (c) textarea + server preview?
Answers `docs/research/web-ui-stack.md` §7 with measurements. Throwaway; fictional notes only.

## Verdict

- **v1: (c) textarea + server preview.** Zero JS, byte-exact if the server restores line endings.
- **v2: (a) CodeMirror 6, `cm-lean` entry — one committed esbuild file, 105 kB gz, byte-exact.**
- **(b) Milkdown: reject as the body editor.** 0 of 8 notes survive load → save unchanged, even
  tuned and with a wikilink plugin. Each Obsidian-style feature it doesn't know becomes another
  plugin you have to write and maintain, and a missed one corrupts the file without any error.
  Revisit only as an optional "rich view" that saves through a diff-review step.

## Versions

codemirror 6.0.2 · @codemirror/view 6.43.13 · @codemirror/state 6.7.6 · @codemirror/lang-markdown 6.5.2 ·
@milkdown/kit + crepe 7.22.2 (prosemirror-view 1.42.6) · esbuild 0.28.2 · jsdom 29.1.1 · node 24.14.

## Round-trip (load → serialize, no edits)

8 samples, 153 lines (`samples/`, built byte-exact by `make-samples.mjs`). Changed lines = `diff` `<`+`>` count.
Byte equality checked with `Buffer.equals`. Reproduce: `node make-samples.mjs && node roundtrip.mjs && sh count.sh`.

| mode | 01 fm+wiki | 02 lists | 03 tables | 04 fn+callout | 05 code+html | 06 breaks/ws | 07 CRLF | 08 mixed | total | byte-exact |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| CM `doc.toString()` | 0 | 0 | 0 | 0 | 0 | 0 | 22 | 0 | 22 | 7/8 |
| CM `lineSeparator` + `sliceDoc()` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **0** | **8/8** |
| Milkdown, whole file | 19 | 27 | 18 | 5 | 10 | 10 | 23 | 31 | 143 | 0/8 |
| Milkdown, body only | 9 | 27 | 18 | 5 | 10 | 10 | 13 | 19 | 111 | 0/8 |
| + tuned remark-stringify | 9 | 17 | 18 | 5 | 10 | 10 | 13 | 17 | 99 | 0/8 |
| + tuned + wikilink node | 1 | 17 | 18 | 5 | 10 | 10 | 13 | 11 | **85** | 0/8 |

CodeMirror: exact as expected, with one trap. The default state splits on `\r\n|\r|\n` and
`doc.toString()` joins with `\n`, so CRLF files come back as LF. Fix: set
`EditorState.lineSeparator.of(detected)` and read with `state.sliceDoc()`, as `entries/cm-*.mjs` do.

Milkdown (tuned = `bullet:'-'`, `emphasis:'_'`, `listItemIndent:'one'`, `incrementListMarker:false`, `rule:'-'`, …):

- **Breaks meaning**
  - Frontmatter, if passed in: `---` → `***`, YAML → setext heading + list, `[[x]]` → `\[\[x]]`.
    Must split the frontmatter off. Even then the blank line after `---` is lost (01, 08: 1 line each).
  - Wikilinks without a plugin: `[[id|alias]]` → `\[\[id|alias]]`, `![[img]]` → `!\[\[img]]`. Link graph broken.
  - Callouts: `> [!note]` → `> \[!note]` (04, 08). Obsidian no longer sees a callout. Needs its own plugin.
  - **Wikilink inside a table** (`[[robin-vale\|Robin]]`): GFM unescapes `\|` before the inline
    parse. The hand-written wikilink node then writes back `[[robin-vale|Robin]]`, which **adds a
    table column** (03). Every custom node needs escaping that depends on where it sits.
    Without the plugin, it stays escaped but the wikilink is broken.
- **Byte-only, every save** (git-diff noise, `version` hash churn):
  - Table cells re-padded; compact `a|b` tables expanded.
  - Two-space hard break → `\`; trailing whitespace and whitespace-only lines dropped; runs of blank lines collapsed.
  - `***` → `---`; `~~~` → backtick fence; indented code → fenced.
  - `5 * 3` → `5 \* 3`; `?a=1&b=2` → `\&`; bare URL → `<url>`.
  - `<!-- managed:start -->` regions gain blank lines inside. a2kay managed regions would shift.
  - Ordered list: tight → loose, `3.` → `1.` (same single list in CommonMark; bytes change).
  - CRLF → LF.
- Preserved: footnotes, task lists (incl. nested), `*`/`_` emphasis choice, setext heading, HTML blocks.

No remark-11-compatible wikilink plugin installs cleanly. `remark-wiki-link` 2.0.1 targets
micromark 0.x. `@flowershow/remark-wiki-link` 4.0.0 was published without `dist/`. So
`milkdown-wikilink.mjs` (~40 lines: remark transform + `$node` + to-markdown handler) is hand-written.

Headless harness gotchas (jsdom): set the jsdom `Event`/`CustomEvent` on `globalThis` (Milkdown's ctx
dispatches `new CustomEvent` on `window`), plus `addEventListener`/`dispatchEvent`, and stub
`getClientRects`. With those, the real `Editor` + view runs in node.

## Bundle size (esbuild `--bundle --minify --format=esm`, gzip -9)

| entry | contents | min | gz | files |
|---|---|--:|--:|---|
| `cm-basic` | basicSetup + `markdown()` + wikilink | 612 kB | 208 kB | 1 js |
| `cm-minimal` | minimalSetup + `markdown()` + highlight + wikilink | 513 kB | 177 kB | 1 js |
| **`cm-lean`** | minimalSetup + `LanguageSupport(markdownLanguage)` + highlight + wikilink | 320 kB | **105 kB** | **1 js** |
| `mk-kit` | Editor + commonmark + gfm + history + wikilink | 457 kB | 140 kB | 1 js + hand-written CSS |
| `mk-crepe` | Crepe (ready UI) | 2.77 MB + 1.51 MB css | 918 kB + 961 kB | js + css (katex fonts) |

- `markdown()` pulls in `lang-html`, which brings `@lezer/javascript` and the CSS grammar (~100 kB gz).
  `markdownLanguage` alone drops it. HTML inside notes is then not highlighted (an acceptable loss).
- One `@codemirror/state` instance in every bundle (checked with `breakdown.mjs` on the metafiles).
  So the duplicate-state trap from the research doc only affects separate esm.sh files, not one bundle.
- Crepe pulls in all of `@codemirror/legacy-modes`, every `@lezer/*` language, and katex. Not viable.
- Reproduce: `sh build.sh` (outputs to `dist/`, gitignored), `node breakdown.mjs cm-lean`.

## CSP (MCP App sandbox)

- MCP Apps default CSP (`docs/research/mcp-apps-as-web-ui.md`): `script-src 'self' 'unsafe-inline';
  style-src 'self' 'unsafe-inline'`. Inline bundle + runtime styles both work. **CSP doesn't block either editor.**
  The research doc's "editors are better as browser UI than MCP App" isn't a CSP issue.
- CodeMirror (style-mod): mounted in a **Document**, it injects a `<style>` tag (needs `'unsafe-inline'`,
  or a nonce through the `EditorView.cspNonce` facet). Mounted in a **ShadowRoot**, it uses
  `adoptedStyleSheets` (CSSOM). CSP `style-src` doesn't restrict that, so it works under a strict CSP too.
- Milkdown kit / ProseMirror: no `<style>` injection found (no `createElement("style")`, `insertRule`,
  or `adoptedStyleSheets` in the code). prosemirror-view sets styles through `el.style.cssText` (CSSOM, allowed by CSP).
  But preset-gfm table cells render `style="text-align: …"` attributes through the schema's toDOM.
  A strict `style-src` without `'unsafe-inline'` blocks those (alignment is lost, nothing breaks). It needs
  a stylesheet you write yourself (ProseMirror base CSS plus theming); that can be inline in the shell.
- In the MCP App the size constraint is real. The default CSP blocks external scripts unless they're
  declared in `resourceDomains`, so the bundle gets inlined into the HTML resource: 105 kB gz for `cm-lean` is fine.

## Textarea (c) — measured in jsdom

- The HTML parser **drops one leading newline** after `<textarea>`. Always emit `<textarea>\n{{ body }}`.
- `.value` turns CRLF into LF; form submission sends CRLF. The server must restore the file's own
  line ending before hashing/saving. (The same applies to CodeMirror if its doc is posted through a form field.)
  Files that mix line endings can't round-trip through either one (both use a single separator). The fix is to refuse to save them or normalize them on purpose.
- With those two rules: byte-exact, 0 kB JS, preview = the existing server renderer via htmx.

## Wikilinks / extensibility

| | effort | round-trip risk |
|---|---|---|
| CodeMirror | `cm-wikilink.mjs`, ~25 lines: `MatchDecorator` mark + Mod-click opens target. Autocomplete of ids = `@codemirror/autocomplete` source, ~30 more | none: text never rewritten |
| Milkdown | `milkdown-wikilink.mjs`, ~40 lines, plus callout node, managed-region node, table-pipe escaping, whitespace policy … each one a new parser→serializer pair | every unknown construct is a silent rewrite |
| textarea | none in the editor; preview renders links server-side | none |

## Effort (rough)

- (c) textarea: ~0.5 day (form, line-ending rule, `version` hidden field, htmx preview).
- (a) CodeMirror lean: ~1–2 days on top (committed `dist/editor.js` built by `npx esbuild`, outside
  `make check`; mount over the textarea as progressive enhancement; wikilink decorate + autocomplete).
- (b) Milkdown: weeks to reach round-trip parity, and parity can't be proven. You'd need a
  byte-diff guard on save ("this save will rewrite N lines — confirm") anyway.

## Files

`make-samples.mjs` → `samples/` · `roundtrip.mjs` → `out/<mode>/` · `count.sh` · `build.sh` → `dist/` ·
`breakdown.mjs` · `entries/*.mjs` · `cm-wikilink.mjs` · `milkdown-wikilink.mjs`.

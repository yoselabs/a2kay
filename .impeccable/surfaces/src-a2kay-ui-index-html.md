---
version: 1
slug: "src-a2kay-ui-index-html"
primary_target: "src/a2kay/ui/index.html"
related_targets: []
---

# Surface brief: owner web UI (src/a2kay/ui)

Mode: Operate. Visitor: the owner, later other people; job: browse and review a typed knowledge vault.
Constraints: no JS build step, Tailwind compiled to style.css, no kind names in JS, dark mode required, AA contrast, phone usable.
Unresolved: font is the system stack (no face chosen); mobile hides the kinds tree; Cmd-K/`/`/Esc, 404 route, wikilink resolution and the unresolved-link crash are bugs from the 2026-11-12 review, not in this pass.

## Direction contract

THESIS: A quiet, standard working tool: rail, page, relations panel, with one cobalt accent, refusing decoration and the dark-slate-and-purple AI default.
OWN-WORLD: Cool neutral. Slate neutrals tinted cool, white and near-white grounds in light, deep slate in dark; one cobalt accent (accent-600 #2f5bd8) for links, selection and the review mark; system sans; hairline rules; small tabular figures; muted labels at AA contrast.
STORY: The owner opens it, sees where things are, reads an entity and its relations, and spots what needs review without reading chrome.
FIRST VIEWPORT: Top bar with name and search; left rail with views then kinds; centre page with title, fields and body; right rail with relations panels; review marks in the accent.
FORM: Standard category look, cool reading (grounded, chosen by the owner from a round that also offered Hydrographic Chart, Japanese High-Density and two other standard tones); seed: seed:ec4c6c2689989e5f.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

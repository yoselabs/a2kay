# Companies pilot — `claims:` → `statements:` transform (prep)

## 0. Scope

The narrow, immediate slice of the K→a2kay migration: two K `company` entities carry
legacy `claims:` frontmatter that must become the `statements:` primitive shipped by
steps 2–4 (nested-field-validation → statement-primitive → reify-statements →
evidence-strength-and-basis). This doc freezes the transform rules and surfaces the
decisions the real data forces, so execution is mechanical once the a2kay MCP tools are
connected. Names here are the repo's anonymized stand-ins (`acme`, `contoso-capital`,
`Robin Vale`); the real vault keeps its own names.

Prep only — no vault writes. Execution needs the a2kay MCP server live in-session.

## 1. Source shape (confirmed against the real vault, structure only)

Both companies use the same legacy per-claim shape (list items, one map each):

```yaml
claims:
- claim:      <assertion text>        # ALWAYS present
  entity:     '[[Robin Vale]]'        # ~¾ of claims carry it; a link to the object
  since:      2017-04                  # sometimes (tenure/contract start)
  until:      2026-01                  # rarely (a closed interval)
  confidence: high | medium            # ALWAYS present
```

Counts: `acme` ≈ 8 claims (6 with `entity`, 3 with `since`); `contoso-capital` a
handful (one carrying `until`). `confidence` present on every claim, values `high` /
`medium`.

## 2. Target shape (D3, shipped)

```yaml
statements:
- content:  "<assertion text>"          # REQUIRED
  link:     "[[Robin Vale]]"          # optional — the interconnected object entity
  evidence: ["[[some-doc]]"]          # optional — links to supporting sources
  # basis: DERIVED, never authored (asserted < corroborated < documented)
```

## 3. Field-by-field transform

| K `claims` field | a2kay `statements` field | Rule |
|---|---|---|
| `claim` (text) | `content` | Direct copy. Required both ends. |
| `entity` (`[[link]]`) | `link` | Direct copy; absent → omit. |
| `confidence` (`high`/`medium`) | folds into `content` tone | Never feeds basis (D1). `high`→plain, `medium`/`low`→hedge word. See §4 D-A. |
| `since` / `until` (dates) | folds into `content` prose | Natural temporal phrasing in the same sentence. See §4 D-B. |
| (none in source) | `evidence` | No source evidence links → omit. |
| (none in source) | `basis` | Derived at index. No evidence ⇒ every migrated statement = `asserted`. |

## 4. Decisions the real data forces (confirm before execution)

**D-A. `confidence` does not feed basis; it folds into the content prose as tone.**
[RESOLVED] basis is derived only from `evidence` links (none exist yet), so **every
migrated statement derives to `asserted`** — a former `high` and a former `low` land
identically. That is the intended D1 honesty (say-so ≠ proof), but the confidence value
would otherwise be lost. Resolution: **fold it into the `content` sentence as tone, not
a field.**

```
  high    → the sentence states the claim plainly (a confident assertion needs no hedge)
  medium  → a soft hedge carries it   ("reportedly", "appears to")
  low     → an explicit hedge          ("possibly", "unconfirmed")   (none in real data)
```

Nothing structured, nothing lost, basis stays `asserted` for all until real evidence
arrives and moves it up. Confidence is preserved only as human-readable prose — it can
never masquerade as basis.

**D-B. `since` / `until` have no home — the statement primitive shipped without temporal
fields.** Real claims carry them; dropping them is lossy (violates the "losslessly"
goal). Three options:

```
  (a) Fold into content     content: "Robin's employer (since 2017-04)"
      ───────────────────    lossless-as-prose, zero schema change, but the date is no
                             longer structured/queryable.
  (b) Add optional since/    a small ontology addition to the statements sub-schema
      until to statements    (nested-field-validation already supports it). Structured
                             + queryable, but a schema step before the pilot can run.
  (c) Drop                   lossy. Rejected — contradicts the primitive's reason to exist.
```

[RESOLVED] **(a) fold `since`/`until` into `content`** as natural temporal phrasing
(`"...since April 2017"`), same sentence as the assertion — keeps the pilot unblocked,
loses no information. File (b) as a follow-up if structured temporal querying on
statements is later wanted. This is exactly the kind of rule the step-6 ingestion
constitution should record ("a temporal qualifier folds into the statement text until a
temporal field exists").

## 5. Idempotent, replay-safe execution (reuse the readiness manifest pattern)

Per `k-migration-readiness.md` §3: the AI judgment (this transform, per claim) is spent
**once** and frozen. For two companies with ~12 claims total the manifest can be inline,
but the discipline holds: freeze the `content`/`link` decisions, then the writer upserts
each company's `statements` block keyed by the company's `source_path`, reusing a2kay's
content-hash / `if_version` skip so a re-run is a no-op. No AI re-spend on replay.

Execution path once tools are live:
1. Read each company's current frontmatter (`entity.read`).
2. Build the `statements` list per §3 + the §4 decisions.
3. `entity.update(type=company, id=…, frontmatter={statements: […]})` — whole-block
   submit (frontmatter stays whole per the partial-writes decision), guarded by
   `if_version`.
4. Reindex reifies statement nodes + edges and derives `basis` (= `asserted`, no
   evidence yet). Verify node/edge/basis counts.
5. Leave the legacy `claims:` key removed only after the `statements` projection is
   confirmed sane (non-destructive: keep a git commit boundary so it's revertible).

## 6. What the pilot will teach step 6

- Whether `content` should ever carry the qualifier or always the bare assertion (D-B).
- Whether a bare-assertion statement wants an explicit `asserted`-evidence stub (design
  Open Question 4) or the empty-evidence floor is enough (current: floor is enough).
- The first concrete ingestion-constitution rules ("confidence never migrates to basis";
  "temporal qualifier folds into content until a field exists").

# A2K Glossary

The canonical vocabulary of A2K. Every domain concept has **exactly one** name here, and each
concept is defined in terms of the one above it — the vocabulary is a chain, not a bag of words.

**Rule of use:** a class, field, verb, wire key, or reason string that names a concept below MUST
use that concept's canonical spelling. When two words could name the same thing, the stray is a bug;
when two words name genuinely different things, both appear here with the distinction stated. This
file is the source of truth for a terminology review — code is expected to match it, not the reverse.

---

## The spine

```
Vault ─ the .md corpus; the single source of truth
  └─ Entity ─ the domain object as agent/user sees it        path = identity
       ├─ Type ─ the entity's OKF classifier                 wire/frontmatter key: type
       │    └─ EntityType ─ the ontology *definition* of a Type
       ├─ Field ─ a typed frontmatter slot on an entity      FieldSpec
       └─ Relation ─ a *declared* ontology arc to another Type   RelationSpec (design-time)
  ⇩ projected into
  Graph ─ a derived, rebuildable index (a *Store*)
       ├─ Node ─ an Entity's projection into the graph       Node (runtime)
       └─ Edge ─ a Relation *materialized*                    Edge (runtime)
            │      classified by edge_type ∈ {contained_in, wikilink, frontmatter_ref}
            ├─ ref ─ a frontmatter reference, pre-resolution
            ├─ wikilink ─ a [[...]] in body prose
            └─ backlink ─ an inbound Edge, seen from the target
  Validation
       ├─ Check ─ the *rule* identifier                       CheckName
       └─ Finding ─ a Check's *result*                        Finding / SchemaFinding
            └─ Violation ─ a new, gate-blocking Finding        GateViolation
```

---

## Core concepts

### Vault
The user's corpus of Markdown files and the root A2K governs. The single source of truth; everything
else is derived from it. Canonical: **vault** (never "kb", "repo", or "store" for this concept).
Code: `vault_root`, `VaultLayout`, `validate_vault`, `trust_vault`.

### Entity
The domain object as the agent and user see it: one addressable note, identified by its **path**
(path-as-identity, ADR 0032). Canonical: **entity**. Code: `EntityURI`, `EntityRead`, `EntityRef`,
the `entity` router. An entity is *projected* into the graph as a [Node](#node) — same object, different
layer; do not use "node" on the public/entity surface or "entity" inside the graph internals.

### Type
An entity's **OKF classifier** — what kind of thing it is (`project`, `research`, `person`, …).
This is A2K's single required classifier and follows OKF's canonical spelling. Canonical: **type**
everywhere a human or agent reads — on the wire, in frontmatter, and as the DB `node` column. In
Python it is written **`type_`** (trailing-underscore, PEP 8, exactly as the `list_` verb) because
`type` is a builtin: same concept, minimally quirked only where the language forces it, never a
distinct name. **No other spelling of the entity classifier exists** — not `entity_type`, not `kind`,
not `schema`. (The sole exception is the upstream a2kit a2effect `kind` on error classes, which is a
different vocabulary A2K does not own; see [effect category](#effect-category).)

### EntityType
The **ontology definition of a Type**: its file pattern, fields, relations, shape, and trigger. One
`EntityType` *is* one Type's schema. Canonical class: **`EntityType`**. When code holds such an object
in a local it may be called `schema` (an `EntityType` object) — distinct from `type_` (the `str`
classifier value in Python, wire/DB `type`) and from the [meta-schema](#meta-schema) (the JSON Schema
that validates a type *definition*). These three — `EntityType` / `type_` / `meta_schema` — are a
deliberate three-way distinction, never a synonym set.

### Field
A typed frontmatter slot declared on an [EntityType](#entitytype). Canonical: **field** (never
"attribute" or "property" as a domain term). Code: `FieldSpec`, `FieldDescription`.

### Relation
A **declared** ontology arc from one Type to another (design-time intent). Canonical: **relation**.
Code: `RelationSpec`, `RelationDescription`, `required_relations` / `allowed_relations`. A relation is
*materialized* at runtime as an [Edge](#edge).

---

## Graph layer (derived)

The **Graph** is a rebuildable index projected from the Vault — a *Store* (see [Store](#store)),
never the source of truth. Losing it is never data loss; it re-derives from the `.md` files.

### Node
An [Entity](#entity)'s projection into the Graph. Canonical: **node**. Code: `Node`, the `node` table,
`node_count`. Same object as the entity; "node" is the graph-layer name for it.

### Edge
A [Relation](#relation) **materialized** in the graph — an actual arc between two nodes. Canonical:
**edge**. Code: `Edge`, the `edge` table, `WalkEdge`, `proposed_edges`.

### edge_type
The **edge classifier** — the mechanism by which an edge exists: `contained_in` (structural
parent→child), `wikilink` (`[[...]]` in prose), or `frontmatter_ref` (a typed reference). Canonical:
**`edge_type`**. This is a *different axis* from [Type](#type) (which classifies entities), but it is
still a classifier and so uses the same word: in A2K, **every classifier is a `type`**. There is no
`edge_kind`.

### ref
A frontmatter **reference** to another entity, before it is resolved to a URI. Canonical: **ref**.
Code: `frontmatter_ref`, `BrokenRef`. A ref is one origin of an [Edge](#edge).

### wikilink
A `[[...]]` link in body prose. Canonical: **wikilink**. Code: `WIKILINK_RE`, `edge_type="wikilink"`.
Another origin of an [Edge](#edge).

### backlink
An inbound [Edge](#edge), viewed from its target. A *view*, not a stored kind. Canonical: **backlink**.
Code: the `backlinks` verb.

---

## Validation

### Check
The **identifier of a validation rule** (e.g. `id_mismatch`, `type_mismatch`,
`composition_unknown_type`). Canonical: **check**. Code: `CheckName`, the `check` field.

### Finding
A [Check](#check)'s **result** on one entity. Canonical: **`Finding`** (`check` + `reason`). Severity
is carried by which bucket the finding lands in on a `ValidationResult` — `warnings` (warn-severity)
or `errors` (block-severity) — not by a separate class. A finding is data, describing an observed
problem. Do **not** confuse it with a raised [typed error](#typed-error): a `Finding` is never thrown.
Schema-level findings (problems with an [EntityType](#entitytype) rather than an entity) are
`SchemaFinding`.

### Violation
A **new, gate-blocking [Finding](#finding)** raised at the sync gate — a finding that is both
block-severity and newly introduced by the change under evaluation. Canonical: **`GateViolation`**. It
is a graded member of the Finding family, not a separate concept; the distinct name marks "new + gate-
blocking", the thing that fails a sync.

### reason
The **machine-readable subtype** of a finding or error (`details["reason"]`, `Finding.reason`).
Distinct from the human message. Canonical: **reason**.

---

## Errors (the raised taxonomy)

### typed error
A **raised exception** in the `A2KayError` taxonomy (`NotFoundError`, `ValidationError`,
`UnknownTypeError`, …). This is control flow, distinct from a [Finding](#finding) (which is data).
The name collision the glossary exists to prevent: a validation *`Finding`* is not a *`ValidationError`*
exception. Code: `core/typed_errors.py`.

### effect category
The a2kit **substrate** classifier on every typed error — `input | auth | policy | infra | bug` —
exposed as the `kind` ClassVar and the `error:<kind>` audit string. This is the **one place `kind`
legitimately survives**, because it is upstream a2kit vocabulary A2K does not own and cannot rename.
It is *not* the entity [Type](#type). Canonical (upstream): **`kind` (effect category)**.

---

## Storage & registry

### Store
A **derived, backing sidecar** for the Vault: `GraphStore`, `OntologyStore`, `SearchStore`,
`AuditStore`, `TrustStore`. A Store is rebuildable from the Vault; it is never the source of truth.
Canonical suffix: **`*Store`**. Distinct from [Vault](#vault) (the source) and "repo" (the git sense).

### Ontology
The **whole type system** — the set of all registered [EntityType](#entitytype)s. Canonical:
**ontology**. Code: `OntologyStore`, the `ontology` router, `bootstrap/ontology/`. Distinct from a
single `EntityType` ("a schema") and from the [meta-schema](#meta-schema).

### meta-schema
The **JSON Schema that validates a Type *definition***. Canonical: **`meta_schema`** / meta-schema.
Not to be conflated with an [EntityType](#entitytype) (one type's schema) — the meta-schema validates
that an EntityType is itself well-formed.

---

## Naming conventions (identity vs display vs surface)

| Concept | Canonical | Means | Not |
|---|---|---|---|
| identifier of a type/field/relation/job | **name** | machine identity | title, label |
| human display string of an entity | **title** | what a human reads | name, label |
| an exposed MCP/CLI/HTTP operation | **verb** | a callable surface op | operation, tool, action |
| the classifier of an entity | **type** (`type_` in Python) | OKF kind-of-thing | kind, schema, entity_type |
| the classifier of an edge | **edge_type** | link mechanism | edge_kind |

**One-line laws:**
- Every classifier is a **`type`** (the entity classifier `type`, written `type_` in Python for the
  builtin; `edge_type` on its own axis) — never a `kind`, except the upstream a2effect `kind` (effect
  category), which A2K does not own.
- An **Entity** (public) is a **Node** (graph) is a **Document** (on-disk file) — three layer-names for
  one object; use the layer's name.
- A **Relation** (declared) becomes an **Edge** (materialized); a **ref**/**wikilink** is an edge's
  origin; a **backlink** is an edge viewed from its target.
- A **Check** (rule) yields a **Finding** (result); a **Violation** is a new gate-blocking Finding; a
  raised **typed error** is control flow, not a Finding.

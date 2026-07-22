# Design — a lean L0 type menu

## D1 — The split is "routing" vs "structure", not "some fields vs others"

The question a cold agent asks at connect time is *which kind do I reach for, and where
does it live*. That is answered by three things: `name`, `when_to_use`, `location`.

Everything else on `TypeLine` answers a different question — *how do I shape this entity
once I have chosen it*: `shape` (leaf/container), `required_relations` (a count),
`composition` (child cardinalities). That is write-time information, and it already has
a dedicated home in `ontology.describe`, which returns the full field schema and the
constitution slice for one kind at the moment of writing.

So the tier line is not arbitrary trimming to hit a number. It is the boundary that was
already implicit in having `describe` at all.

## D2 — `location` moves onto the type line rather than staying a parallel array

`where_to_look` is `[{type, location}]` and `ontology` is `[{name, when_to_use, …}]`.
Both enumerate all 18 names. That duplication is ~18 × the average name length plus the
JSON scaffolding of a second array — 1036 chars for 18 facts that are each one short
string.

A type's location is a property of the type. Modelling it as a join keyed on name was
the accident.

The standalone section stays available (explicit `sections=["where_to_look"]`, or L1) so
no caller that depends on it breaks; it simply leaves the default manifest.

## D3 — The ceiling comes DOWN, and the composition is pinned

Three upward bumps in three changes is the real finding. A ceiling that only ratchets up
measures nothing; it records what happened.

So this change lowers it to **5000** against a measured ~4376, and adds a second
assertion that the type menu is under **60%** of the manifest. The second one matters
more than the first: a bare total tells you the budget broke, while the share tells you
*what broke it*, which is the thing three previous bumps failed to attribute.

This does mean adding kinds eventually pushes on the ceiling again — 18 kinds at ~155
chars each is 2796, so roughly 30 kinds would reach it. That is the correct next
conversation (a menu that pages, or is scoped to the kinds a vault actually uses), and
it is a real design question rather than a number to nudge.

## D4 — L1 is a strict superset of today's L0

Nothing leaves the manifest. `detail=True` returns every field L0 returns today, plus
the standalone `where_to_look`. The only observable change for an L0 caller is that
three write-time fields are absent and `location` is present.

This keeps the change reversible in review: if the split is wrong, the fix is moving a
field back across the tier line, not reconstructing deleted data.

## Rejected — shortening `when_to_use`

The obvious cheap win: `stage`, `register`, and `journal` carry 191–203 char triggers,
about 600 chars between them. Rejected because those three are precisely the kinds an
agent routes to *wrongly* without the explanation, and `attachment-ingestion` already
paid this tax once by clipping `inbox_file`'s trigger to protect the budget. Trimming
the thing that makes the menu work in order to fit the menu is the wrong direction; the
duplication and the write-time fields are free to cut by comparison.

---
id: 0064
title: A set field is swapped whole by an update that names it in replace
statement: update(fields=…, replace=[set names]) swaps those set fields for their listed members; intro marks a set field with set=true; fields alone still refuses a set.
concerns: [mcp]
status: accepted
decided_by: owner
updated: 2026-10-20
---

# 0064 — A set field is swapped whole by an update that names it in replace

## Context

`fields` replaces any value it names, except a `set[…]`: sending one there is refused (fields-sets), because
resending a whole set loses members another writer added in between. `add` and `remove` change members and
commute. An agent that wanted to swap a speaker found the refusal by failing, and `intro(kinds=[…])` showed a set
only through its type text (`set[link[person]]`), which a cold agent does not read as "different from a list"
(feedback round 2, a2kay-wl94.7).

## Decision

1. **`update` takes `replace`: a list of top-level set field names.** Each named set must also be in `fields`, as a
   list; its members become the set. The server turns it into the `remove` of the held members the list leaves out
   and the `add` of the listed ones, so links resolve, members are checked and `members` reports the result as for
   any set change. An empty list empties the set. A name that is not a set, or is not in `fields` as a list, is
   refused. A call with `replace` needs `version`: a swap does not commute.
2. **`intro(kinds=[…])` marks a set field `set: true`**, beside the type; the refusal of a set in `fields` names
   `replace`.

## Consequences

- The swap is an explicit act, written next to the field it affects; a plain `fields` write still cannot drop a
  member by accident.
- Nested sets (inside an object) are not swappable this way; they keep `add` and `remove`.

## Rejected

- `replace=true`, one flag for the call: it replaces every set named in `fields`, so a field sent for another
  reason is swapped with it. A list of names states which.
- Letting `fields` replace a set when it is sent whole: the refusal exists because that loses concurrent members.
- A separate `swap` object (`swap={"attributed_to": [...]}`): a second place to put a field's value.

## History

- 2026-10-20: accepted (feedback round 2, a2kay-wl94.7).

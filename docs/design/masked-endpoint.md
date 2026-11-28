# Masked endpoint — design draft (pre-grill)

Status: draft for `grill-with-docs`. No ADR, no code yet.
Term: **mask** (a stable stand-in for a name). Not "redact": that word already means dropping args in
`services/audit_middleware.py`.

## Goal

A second MCP mount (`/mcp-masked`) where an agent reads all data, but no person or org name is readable.
Text copied from a masked session into a normal a2kay session must resolve to the real entities there,
with no manual mapping.

## Finding that changes the premise

`person` and `org` ids are name slugs (`id: {type: slug}`, `People/{slug}/README.md`). The id is the
name: it leaks through `type/id`, every `[[person/robin-vale|Robin]]` anchor, file paths and the web link
(ADR 0089). So ID-coding cannot reuse the id. The mask is a new value.

No key survives a rename today (`SERVER_OWNED` has no stable uid), so a mask derived from the slug breaks
on rename. The mask is minted once and stored.

## Design

### 1. The mask

- Form: `person/~k7f2`, `org/~q9x1` — kind prefix plus an opaque code. Syntactically distinct, so it is
  found in pasted text by a regex and never collides with a real name.
- Rejected: fake realistic names (faker seeded by id). They collide with real names in the vault, cannot
  be told apart from real text after a paste, and the normal session cannot resolve them.
- Stored in a side table `mask(code, uri)`, minted on first exposure, re-pointed by the rename/move path.
- **Paste-back costs nothing new:** the mask is added to `node_keys` as one more resolution key. In the
  normal session `read(ref="person/~k7f2")` and `[[person/~k7f2]]` resolve like an alias does.

### 2. Where the transform runs

One codec at the transport layer of the second mount, not per verb. It fails closed: a verb or channel
not passed through the codec is not exposed on that mount.

Channels the codec must cover:

| channel | treatment |
|---|---|
| `type/id`, refs, anchors, parent | slug → mask |
| title, aliases, legal_name | → mask |
| frontmatter fields | dictionary pass (below) |
| body prose | dictionary pass + unknown-name pass |
| `find` snippets, highlights | same codec as body |
| error messages (`duplicate_entity`, `link_label_mismatch` name things) | codec over the message |
| `intro`, resources | codec |
| web link (ADR 0089) | dropped: it is a slug path |
| attachments (binary) | refused: cannot be scrubbed |
| emails, URLs carrying names (linkedin `/in/…`), domains | pattern pass → `email/~…`, `url/~…` |

### 3. Names inside body and frontmatter

Two passes, in order:

1. **Dictionary pass (exact, reversible).** Source: every `person`/`org` node's `node_keys` (title,
   aliases, legal name). Multi-pattern match (Aho-Corasick), longest first, word-boundary aware.
   Wikilinks are rewritten from their anchor, not their label.
2. **Unknown-name pass (best effort).** A local NER model (no provider call) catches names with no
   entity. Each gets a mask in the same table, pointing at a free-text record rather than a uri, so the
   normal session can still look it up (`read(ref="name/~…")`).

What the dictionary pass misses (so the mount cannot promise "no name readable"):

- inflected forms in Russian text (the stored name is nominative)
- first-name-only and ambiguous names ("Robin" matching two people, or a common word)
- speech-to-text misspellings in transcripts
- people with no entity (NER-only, so probabilistic)
- names inside URLs, file names, code blocks

Mitigations, in cost order: store common inflections as aliases; speaker labels in transcripts map to
masks at import; a body whose NER confidence is low is withheld rather than shown.

### 4. Inbound direction: names in, masks out

Owner decision: a name the owner types is fine to send. The provider already has it. The rule
covers output only. Example: the owner says "meeting with Robin Vale tomorrow".

1. `find(text="Robin Vale")` resolves by the real name and returns `person/~k7f2`, never the name.
2. `create(task, about=person/~k7f2, body="meeting with Robin Vale")` is accepted. Inbound text is
   stored as written (the vault is local). Masks in inbound text become anchors.
3. The reply masks everything, including the title and body the agent just wrote.
4. A name with no match returns "no match". The agent may offer to create the person, and the create
   returns a mask.

So the mount is read-write from v1. A plain-text mask in an inbound body becomes a wikilink. The stored
body therefore differs from what the agent sent, and the verb's contract says so.

Not a leak: within one session the model learns "Robin Vale = `person/~k7f2`" because the owner
said it. The mask is per vault, not per session, so it lets a later session join the two only if the
owner names the person again.

## Grill decisions (2026-11-25)

- **Selection without credentials.** The local server cannot see which Claude account is signed in.
  MCP sends only the client's name and version. The owner chooses per connector: `/mcp` serves real
  names, `/mcp-masked` serves masks. No tokens, and no separate macOS user. Accepted risk: a connector
  pointed at the wrong URL serves real names. Same accepted risk for the owner UI and for `cat` on the
  vault. A hook against direct vault reads is a later, low-priority item.
- **Masks work as refs on both surfaces.** `read` and `find` accept a mask anywhere they accept a ref,
  on both surfaces. Output is masked on the masked surface and real on the normal one. On the masked
  surface, `read("email/~8hd")` returns the record with its value still masked, plus where it appears.
- **No unmask verb.** Paste-back is `read` (batch) on the normal surface.
- **No data loss on write.** A masked agent edits a masked view. Its write must never store masks
  over real text, and must never lose the original wording.

## Threat model, revised (owner decision, 2026-11-25)

Supersedes the section below. The reader protected against is **people reading transcripts on
unapproved licenses**, not the model. Consequences:

- `find` keeps its current matching, fuzzy included. Probing by the model is not a concern.
- Nothing is withheld. A name-like span that matches no entity is still replaced, with an
  unknown-name mask `name/~…`.
- No LLM in the pipeline. Only small local, CPU-only models.

### Name detection pipeline (no LLM)

| step | what | catches |
|---|---|---|
| 1 | Name table: every person/org title, alias, legal name, and its first-name and surname tokens, normalized (casefold, Cyrillic↔Latin transliteration). Aho-Corasick over it. | exact names, aliases |
| 2 | Russian morphology (`pymorphy3`): lemmatize each token before lookup; its `Name`/`Surn`/`Patr` tags flag names on their own | case forms (Дениса → Денис) |
| 3 | Fuzzy lookup of tokens against the table: phonetic key plus edit distance ≤ 2 (SymSpell / rapidfuzz) | misspellings, transcription mishears |
| 4 | Small NER: `natasha` (Russian), GLiNER-small (multilingual), both CPU | names with no entity → `name/~…` |
| 5 | Patterns: emails, phones, `linkedin.com/in/…`, domains | contact details |

Learning loop: a step-3 or step-4 hit that is not exact becomes an ask (ADR 0086) in the normal UI:
"is 'Dimitri Baykov' this person?". A yes adds it as an alias, so the next time step 1 catches it.

Rejected: a Bloom filter. The table holds thousands of names and fits in memory as a set. A Bloom
filter adds false positives, cannot say which entity matched, and cannot do fuzzy lookup.

### Two layers: link at write, mask at read

The two layers give defense in depth.

- **Write time (raises recall, guarantees nothing).** The pipeline runs on every `create`/`update`. The
  write result lists each name it found that has no link, in a new `pii_found` next to
  `unresolved_mentions`: the span, the likely person, and a fix. The fix is
  `[[person/x|Dima]]`, and the `link_label_mismatch` rule makes "Dima" an alias, which grows the name
  table. Writes are never refused: a transcript import with 40 names must land. The server does not
  rewrite on its own, because a wrong match would be stored.
- **Read time (the guarantee).** The masked mount always runs the full pipeline. It covers what the
  write step never saw: the existing vault, files edited outside MCP, and job writes.
- **No PII tag in frontmatter.** A link is the mark for a known person. For unlinked spans, the index
  stores their positions as derived data, recomputed on reindex, so nothing goes stale in a file.
- **No forced person creation.** One-off names in a transcript become `name/~…` masks, not junk
  person entities.

### Mask codes

| what | mask | how the code is made |
|---|---|---|
| entity (person, org) | `person/~k7f2` | minted once and stored, so it survives a rename |
| unknown name, email, phone, handle | `name/~…`, `email/~…`, `phone/~…` | keyed HMAC of the normalized value, so the same value gets the same mask everywhere |

The HMAC key is a local secret. Without a key, anyone can hash "Robin Vale" and look the result up
(a rainbow table). An HMAC is one-way, so the mapping is also stored for paste-back.

GitHub (owner decision): a GitHub link stays, unless its user segment is the handle of a known person.
The same rule covers any URL whose path holds a known person's handle. LinkedIn `/in/` links are
always masked.

Mask rotation: no scheduled regeneration. One command re-mints one person's mask when it is known to
be exposed. Old masks stay in the table, so old pastes still unmask.

### Write time today, and the change

Today a write never links a bare name in body prose. A `[[…]]` that binds to nothing or to several
targets comes back in `unresolved_mentions` with candidates. A bare name in a declared ref field binds
by name key. Nothing is refused.

The change reuses that path:

| found in an inbound body | write result | refused? |
|---|---|---|
| name matching a person or org (exact, alias, lemma, fuzzy) | `unlinked_names`: span plus candidate | no |
| name-like span with no match | `unlinked_names`: span, no candidate; the agent may ask the owner and create the person | no |
| email, phone | nothing; the read-time patterns are exact | no |

The server never creates an entity on its own: "Dima" and "Dmitry Baikov" would become two people,
against ADR 0090.

### Paste-back

On the normal mount, a new verb `unmask(text)` returns the text with every mask replaced by its real
value. One call for a whole pasted transcript, instead of one `read` per mask.

PHI is out of scope: a2kay-desj.

## Threat model (owner decision, 2026-11-25, superseded above)

The reader is an **untrusted provider**: Claude Code licenses not approved for this personal data. So
section 3 runs at the strict bar:

- If the passes cannot clear a body (low NER confidence, an unmatched capitalized token run), the body
  is withheld. The reply says it was withheld and why. Search recall drops; that is accepted.
- Attachments are refused.
- Nothing the owner did not type leaves as a name: no aliases or legal names, and no "did you mean".

## Next step

`grill-with-docs` against `CONTEXT.md` and ADRs 0032, 0050, 0089, then `to-spec` into an epic bead.

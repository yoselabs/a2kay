"""Which files in a vault a2kay treats as content, and which it must leave alone.

Three rules, each of which was previously stated in four or five places and enforced in
none:

- **Derived** — a machine-written sibling (`*.distilled.md`). It must be indexer-skipped,
  **event-free** so a regen job cannot re-fire on its own output, and never synced. The
  invariant is valuable and non-obvious, which is exactly why restating it per call site
  was how it got weakened: `reconciler`, `graph_indexer`, `watcher`,
  `migration/provenance` and the write side each answered "is this machine-written?"
  their own way.
- **Config** — a2kay's own tree (`.a2kay/`) and any other dot-directory. Never vault
  content.
- **Retained but excluded** — a top-level `Archive/` (vault-layout D7): it stays in the
  working tree and in git, and is excluded from every derived index.

A **projection file** (`{name}.md` beside a binary attachment, ADR 0054) is machine-written
too, and differs from a derived file on purpose: it is committed and synced (another machine
reads the deck without running a converter), and its text is indexed under its entity, not as
a file of its own. It sits in the attachments folder, so the walk skips it like every
attachment (:func:`is_attachment`); the entity's manifest names it, and its write publishes no
change event.

The three are kept apart rather than collapsed into one "skip" predicate, because they are
not the same statement. A derived file is a2kay's own output; an archived file is the
user's, deliberately parked. Code that only wants one of those meanings can ask for it.

Everything takes a **vault-relative** path, as a string or a `PurePath`. Nothing here
touches the filesystem: these are decisions about a name, so they are testable without a
vault and cannot be made to disagree by what happens to exist on disk.
"""

from __future__ import annotations

from pathlib import PurePath, PurePosixPath

#: The suffix a2kay appends when it writes a derived sibling of an entity (ADR 0037).
DERIVED_SUFFIX = ".distilled.md"

#: The top-level directory that is retained in the vault but never indexed (vault-layout D7).
ARCHIVE_DIR = "Archive"


def _parts(rel: str | PurePath) -> tuple[str, ...]:
    return PurePosixPath(str(rel).replace("\\", "/")).parts


def is_derived(rel: str | PurePath) -> bool:
    """True for a file a2kay wrote as a derived view of something else.

    A derived file is indexer-skipped, event-free and never synced. "Event-free" is the
    part a per-call-site rule keeps losing: publish a change for a regen job's own output
    and the job's trigger fires it again, on itself.
    """
    parts = _parts(rel)
    return bool(parts) and parts[-1].endswith(DERIVED_SUFFIX)


def is_config(rel: str | PurePath) -> bool:
    """True for a2kay's own config tree, or any other dot-directory.

    Keys on a DIRECTORY component, not on the filename: `.a2kay/prompt.md` is config,
    while a file whose own name begins with a dot is a dotfile the user put there.
    """
    return any(part.startswith(".") for part in _parts(rel)[:-1])


def is_archived(rel: str | PurePath) -> bool:
    """True for content under the top-level ``Archive/``.

    The FIRST path segment only, so a folder legitimately named `archive` deeper in the
    tree (``Researches/159/archive/``) is unaffected.
    """
    parts = _parts(rel)
    return bool(parts) and parts[0] == ARCHIVE_DIR


def is_attachment(rel: str | PurePath) -> bool:
    """True for a file inside an entity's attachments folder (``{stem}.attachments/`` or ``attachments/``).

    Attachment bytes belong to the entity, whatever their name: a transcript saved there as
    ``2026-10-13_17-31-22Z.md`` is not a note, and no kind's pattern may claim it.
    """
    return any(part == "attachments" or part.endswith(".attachments") for part in _parts(rel)[:-1])


def is_indexable(rel: str | PurePath) -> bool:
    """True for a markdown file that belongs in the derived indexes.

    The whole-walk predicate: markdown, not derived, not config, not archived, not an
    attachment. The graph and the search index build the same set, and this is why they
    cannot drift apart.
    """
    name = _parts(rel)[-1] if _parts(rel) else ""
    return name.endswith(".md") and not (is_derived(rel) or is_config(rel) or is_archived(rel) or is_attachment(rel))


def derived_sibling(rel: str | PurePath) -> str:
    """The derived sibling's path for an entity file — ``me.md`` → ``me.distilled.md``.

    Appends, never replaces: the suffix goes on the stem, so this can only ever name a new
    file beside the kernel and never the kernel itself.
    """
    path = PurePosixPath(str(rel).replace("\\", "/"))
    return str(path.with_name(path.stem + DERIVED_SUFFIX))


__all__ = [
    "ARCHIVE_DIR",
    "DERIVED_SUFFIX",
    "derived_sibling",
    "is_archived",
    "is_attachment",
    "is_config",
    "is_derived",
    "is_indexable",
]

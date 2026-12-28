"""The vault format version: one integer that says which on-disk shape a vault has (ADR 0051).

``VAULT_FORMAT`` is the shape this a2kay reads and writes. The vault records the shape it is in,
in ``.a2kay/vault-format.yml`` (``format: N``): ``a2kay init`` writes it for a new vault and
``a2kay migrate`` writes it once its steps succeeded. Core reads exactly one format, its own;
there is no compatibility path (constitution article 11). Any other record is refused:

- newer than ``VAULT_FORMAT``: a newer a2kay wrote it; update a2kay and restart;
- older, or no record at all: the vault was made before the record or before the change; run ``a2kay migrate``.

**Bump ``VAULT_FORMAT`` in the same change as any migration step that changes the on-disk shape**
(a kind's id, a folder, a file name, a field's type), and have that step's ``migrate`` run end by
recording the new number (it does, for every step). A change that leaves old vaults readable
needs no bump.

Format 1 is the format of ADR 0050 (ids global per kind, handles per parent). Format 2 renamed six kernel kinds
(ADR 0053). Format 3 moved projections onto attachments and a call's transcript out of its body (ADR 0054).
Format 4 files observations by the month they happened, their ``nature`` by method and ``attributed_to`` as a list
(ADR 0055). Format 5 keeps only the owner's rules in ``.a2kay/constitution.md``; a2kay serves its plugins' rules
from its own code (ADR 0056). Format 6 renames the kind ``call`` to ``conversation``, ``Calls/`` to ``Conversations/``
and ``recorded_at`` to ``started_at`` (ADR 0063, ``a2kay_migrations/recordings/conversations.py``). Format 7 stamps ``source_lost`` on
each decision, question, assessment and option that names no record (ADR 0065, ``a2kay_migrations/knowledge/provenance.py``).
Format 8 brings every conversation's Action items into ``- [ ] (owner) text``, the grammar a write is checked against
(ADR 0075, ``a2kay_migrations/recordings/action_items.py``). Format 9 links a conversation's unassigned ``me`` speaker
to the unique person named by the owner profile and reports unmatched labels (ADR 0076, ``a2kay_migrations/recordings/speakers.py``).
Format 10 retires ``no_excerpt: translated``, rewriting it to ``paraphrased`` (ADR 0081, ``a2kay_migrations/knowledge/excerpts.py``).
Format 11 makes ``stage`` a kind: a project's ``stages`` list becomes stage entities and a page's ``stage`` a link to one
(ADR 0083, ``a2kay_migrations/planning/stages.py``).
Format 12 moves a project's ``research`` list onto each research's ``projects``
(ADR 0085, ``a2kay_migrations/planning/research_projects.py``).
Format 13 brings every vault kind file that is any version a2kay shipped up to the current one, and asks about an edited one
that lacks a declaration (ADR 0088, ``a2kay_migrations/ontology/shipped_kinds.py``).
Format 14 moves each task's ``sources`` into ``derived_from`` and empties ``sources``
(ADR 0075 amendment, ``a2kay_migrations/planning/task_sources.py``).
Format 15 retires ``action_item``, ``conversation.actions_reviewed`` and ``task.source_action``: the notes and the kind file go,
the lines are not converted (ADR 0075 amendment, ``a2kay_migrations/planning/retired_commitments.py``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import VaultFormatError

if TYPE_CHECKING:
    from pathlib import Path

#: The vault format this a2kay reads and writes. Bump with any migration step that changes the on-disk shape.
VAULT_FORMAT: Final = 15

#: The ``source_lost`` reason the format 7 migration stamps on a judgement that predates provenance fields (ADR 0065 item 7);
#: the doctor counts it apart from the reasons an owner or agent wrote.
PREDATES_PROVENANCE: Final = "predates provenance fields (format 7)"

#: Where a vault records its format, under ``.a2kay/``.
FORMAT_FILE: Final = "vault-format.yml"


def format_path(vault_root: Path) -> Path:
    return vault_root / ".a2kay" / FORMAT_FILE


def read_format(vault_root: Path) -> int | None:
    """The format the vault records, or ``None`` when it records none (or the record is unreadable)."""
    try:
        return parse_format(format_path(vault_root).read_text(encoding="utf-8"))
    except OSError:
        return None


def parse_format(text: str) -> int | None:
    """The format a record's text names, or ``None`` when it names none."""
    try:
        raw = YAML(typ="safe").load(text)
    except YAMLError:
        return None
    value = raw.get("format") if isinstance(raw, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def write_format(vault_root: Path, value: int = VAULT_FORMAT) -> None:
    """Record ``value`` as the vault's format."""
    path = format_path(vault_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, f"format: {value}\n")


def format_problem(recorded: int | None) -> str | None:
    """What is wrong with a vault that records ``recorded``, in plain words with what to do; ``None`` when it is this a2kay's format."""
    if recorded == VAULT_FORMAT:
        return None
    if recorded is None:
        return f"this vault records no format (made by an older a2kay); this a2kay reads format {VAULT_FORMAT} - run `a2kay migrate`"
    if recorded > VAULT_FORMAT:
        return (
            f"this vault is in format {recorded}, written by a newer a2kay; this a2kay reads up to {VAULT_FORMAT} - "
            "update a2kay and restart"
        )
    return f"this vault is in format {recorded}; this a2kay reads format {VAULT_FORMAT} - run `a2kay migrate`"


def require_format(vault_root: Path) -> None:
    """Raise :class:`VaultFormatError` unless the vault's recorded format is this a2kay's."""
    recorded = read_format(vault_root)
    if (problem := format_problem(recorded)) is not None:
        raise VaultFormatError(problem, details={"vault": str(vault_root), "vault_format": recorded, "code_format": VAULT_FORMAT})


__all__ = ["FORMAT_FILE", "VAULT_FORMAT", "format_path", "format_problem", "parse_format", "read_format", "require_format", "write_format"]

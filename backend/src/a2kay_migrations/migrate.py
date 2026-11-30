"""Vault migrations: bring an older vault's own files up to the ontology this a2kay ships.

``a2kay migrate`` runs :func:`migrate_vault` on a vault that already exists (core's ``a2kay init`` only makes
new ones). Each step is idempotent and reports in a sentence what it changed, so a
second run says nothing. A step edits the vault's files in place and runs no git command: the
owner's history sees an ordinary edit. (The ``a2kay migrate`` command, not these steps, tags ``HEAD``
before a run that changes the vault's format, refuses a dirty tree, and commits what the run changed as
one commit naming the format when the tree was clean: ``cli.py``.)

The ontology files are edited as YAML documents (comments and order kept, an unchanged file
untouched). Entity files are edited as text, only on the lines a step names, so nothing else in
a hand-written note moves.

Steps:

- The kernel kinds renamed (ADR 0053): ``signal``, ``claim``, ``probe``, ``artifact``, ``capture`` and ``company`` became
  ``observation``, ``assessment``, ``experiment``, ``doc``, ``inbox`` and ``org`` (``kernel_kinds.py``), first, so every
  step after it reads today's names.
- ``call`` became ``conversation`` (ADR 0063, ``conversations.py``): the kind file, ``Calls/`` -> ``Conversations/``, each
  note's ``type`` and ``recorded_at`` (now ``started_at``), every link to a call; the docs and sources that look like a
  chat or a mail thread are named for the owner. Second, for the same reason: the steps after it read ``conversation``.
- Projection per attachment and a call's body as its minutes (ADR 0054, ``records.py``): projection regions become
  projection files, every convertible attachment waits for its projection, a call's inline transcript becomes its
  ``{id}.transcript.md`` attachment and ``audio``/``transcriber`` its ``records``. After the identity steps, so it
  reads the files where they now are.
- Observations by month, by method, naming their source (ADR 0055, ``observations.py``): each observation moves
  into ``observations/{yyyy}/{mm}/``, its ``nature`` becomes the method (the old word in ``extra.nature_was``), a single
  ``attributed_to`` a list, and an edited kind file is retargeted; one without ``derived_from`` is named, not refused.
- A judgement names its record or says it is lost (ADR 0065 item 7, ``provenance.py``): each decision, question, assessment
  and option the provenance rule would refuse gets ``source_lost: "predates provenance fields (format 7)"``, one added
  line; nothing else in a file or any other entity moves.
- Action items in the grammar (ADR 0075, ``action_items.py``): every conversation's Action items section becomes
  ``- [ ] (owner) text`` lines, none dropped; a guess (owner not named, a line that was prose) is named in the ledger.
- Conversation speakers (ADR 0076, ``speakers.py``): fill an unassigned ``me`` only when the owner profile names exactly
  one person; keep held assignments and report every unmatched label. The shipped-kind step refreshes an unedited
  conversation kind; an edited copy remains the owner's to refresh explicitly.
- Excerpt language (ADR 0081, ``excerpts.py``): ``no_excerpt: translated`` is retired; each entity holding it gets
  ``paraphrased``, one line, since the excerpt now carries its own ``lang`` and ``translation``.
- Assessment confidence (ADR 0081, ``assessments.py``): the ``confidence`` line is dropped from every assessment's
  front matter; status and the evidence say how sure we are.
- Stages (ADR 0083, ``stages.py``): a project's ``stages`` list becomes stage entities in the list's order, the pages that
  named one link it, the list is dropped; what it cannot decide (a name no stage has, an order a sorted list may have lost,
  a stage with no dates) becomes a question (ADR 0084, ``questions.py``): ``a2kay migrate`` prints them and exits 3, and
  ``--answers FILE`` finishes the run.
- Research projects (ADR 0085, ``research_projects.py``): a project's ``research`` list is copied onto each research's
  ``projects`` and dropped; an entry whose research does not exist is a question (``research-missing``).
- Task sources (ADR 0075 amendment, ``task_sources.py``): each task's ``sources`` links join its ``derived_from`` and
  ``sources`` is dropped, so it reads back empty.
- Retired commitments (ADR 0075 amendment, ``retired_commitments.py``): ``action_item`` notes and the vault's copy of that
  kind file are deleted (the lines are not converted into tasks), ``actions_reviewed`` is dropped from conversations,
  and a task's ``source_action`` becomes a ``derived_from`` link and an excerpt.
- The vault records its format in ``.a2kay/vault-format.yml`` (ADR 0051), as the last step. A step that changes the
  on-disk shape bumps ``VAULT_FORMAT`` in the same change. A vault in a NEWER format is refused (``cli.py``).
- ``.a2kay/pack.yml``, the marker before packs became plugins, is renamed ``plugin.yml``.
- ``register`` and ``register_item`` became ``list`` and ``list_item`` (ADR 0042 item 12): the
  kind files, every reference to the kinds, the entities' ``type``, links to them, and the
  ``registers/`` folders.
- A field name has one type across the vault (ADR 0042 item 14): the org's ``relationship``
  (a string) and a project's ``origin`` (a link, where a source's ``origin`` is text) are renamed.
- A kind no longer lists its ``children:``; each child names its ``parents:`` (ADR 0042 item 14). The
  parent's list is inverted into the child kind files, merged with any ``parents:`` they hold.
- ``decision.decided_by`` is a required link to a person (ADR 0042 item 13). The vault's copy is
  replaced when it is still the old enum, and only reported when the owner has edited it.
- A kind declares its ``id`` (a number, slug, date, instant or given id) and a position among a parent's files
  (``{n}``) became a ``handle`` per parent; the files carry that number as ``handle``, their id in the file name
  (ADR 0050, ``identity.py``).
- ``org`` joined the kernel plugin: a vault made from the kernel before that gets the kind file.
- A copy of a job a2kay runs from its own package (a bundled job, or one a2kay retired: ``RETIRED_JOBS``) is removed from
  ``.a2kay/jobs/`` (ADR 0080); the output names each and says git keeps it. The owner's own jobs stay. Owner-profile and
  intro regeneration are retired: discovery reads the authored profile, not an AI summary. ``extract_shared_sources`` was
  another: its work is the opt-in ``a2kay migrate --extract-sources`` now (``bibliography.py``).
- A shipped kind file's copy in ``.a2kay/ontology/`` that differs (as parsed YAML: comments, key order and flow style do
  not count) from the shipped file is refreshed when the vault has not edited it, which the ledger
  ``.a2kay/shipped-kinds.yml`` tells (the digest of the shipped file the copy last equalled). An edited copy, or one that
  predates the ledger, is reported with where it differs and left, unless ``a2kay migrate --refresh-ontology [kind ...]``
  names it (no kind: every differing one). A kind the vault has and a2kay does not ship is never touched.
- The vault's ``constitution.md`` holds only the owner's rules (ADR 0056, ``constitution.py``): every rule in it that is
  the text of a kernel constitution a2kay shipped is removed (a2kay sends the plugins' rules from its own code), the
  owner's are kept in place, and the output says which. Before the seed step, so that step sees the owner's file.
- ``constitution.md`` and ``prompt.md`` start as stubs and are owner-authored after, and follow the same ledger: a copy
  that still equals the stub it last equalled is refreshed; an edited one is left, and reported only when it still
  teaches a concept the design removed (naming which). ``--refresh-ontology prompt`` replaces an edited prompt; a bare
  ``--refresh-ontology`` never touches it. ``constitution`` is not refreshable: it holds only the owner's rules, and
  there is nothing shipped to replace them with. A seed the owner deleted is not brought back.

``a2kay migrate --dry-run`` runs every step on a copy and says what would change (:func:`plan_migration`).
"""

from __future__ import annotations

import difflib
import io
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedSeq
from ruamel.yaml.error import YAMLError

from a2kay.bootstrap.install import (
    kind_digest,
    read_ledger,
    record_shipped,
    record_shipped_seeds,
    seed_digest,
    seed_path,
    shipped_ontology,
    shipped_seeds,
)
from a2kay.core.attachments import is_text_name
from a2kay.core.vault_config import config_path
from a2kay.core.vault_format import VAULT_FORMAT, read_format, write_format
from a2kay.core.vault_paths import is_attachment
from a2kay_migrations.action_items import migrate_action_items
from a2kay_migrations.assessments import migrate_assessments
from a2kay_migrations.constitution import split_constitution
from a2kay_migrations.conversations import migrate_conversations
from a2kay_migrations.excerpts import migrate_excerpts
from a2kay_migrations.identity import migrate_entities, migrate_kinds, migrate_written_ids
from a2kay_migrations.kernel_kinds import KERNEL_KIND_RENAMES, rename_kernel_kinds
from a2kay_migrations.lossiness import lossy_signals
from a2kay_migrations.observations import migrate_observations
from a2kay_migrations.provenance import migrate_provenance
from a2kay_migrations.questions import Inquiry, Question
from a2kay_migrations.records import migrate_records
from a2kay_migrations.research_projects import migrate_research_projects
from a2kay_migrations.retired_commitments import migrate_retired_commitments
from a2kay_migrations.shipped_kinds import was_shipped
from a2kay_migrations.speakers import migrate_speakers
from a2kay_migrations.stages import migrate_stages
from a2kay_migrations.task_sources import migrate_task_sources

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping

    from a2kay.core.layout import VaultLayout

_YAML = round_trip_yaml()
_YAML_SAFE = YAML(typ="safe")

#: The kinds that were renamed, and what they are now called.
KIND_RENAMES: dict[str, str] = {"register": "list", "register_item": "list_item"}

#: Bundled jobs a2kay no longer ships; a vault's copy of one is removed by ``_job_copies`` with the bundled ones.
RETIRED_JOBS: tuple[str, ...] = ("extract_shared_sources", "profile_regen", "intro_regen")

#: Fields renamed so that one name has one type: (kind, old name, new name, the old type's prefix).
FIELD_RENAMES: tuple[tuple[str, str, str, str], ...] = (
    ("org", "relationship", "relationship_type", "string"),
    ("project", "origin", "origin_party", "link["),
)

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE_LINE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[\w.]+)['\"]?[ \t]*$", re.MULTILINE)
_OLD_KIND_WORDS = re.compile(r"\b(register_item|register)\b")
_OLD_LINK = re.compile(r"\[\[(register_item|register)/")
_OLD_BARE_REF = re.compile(r"(?<![\w/\[-])(register_item|register)/(?=[\w-])")
_OLD_FOLDERS = {"registers": "lists", "Registers": "Lists"}


#: Concepts the design removed, each as ``(pattern, what it was)``. A file a2kay ships must not teach one
#: (a test holds it to that), and ``migrate`` names the ones an owner-edited seed still carries.
REMOVED_CONCEPTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?<!Y-)\bstatements?\b", re.IGNORECASE),
        "the removed `statement` concept (a fact is an observation, a judgement an assessment)",
    ),
    (re.compile(r"\bcorroborated\b"), "the old strength `corroborated` (the ladder is felt < asserted < reported < documented < measured)"),
    (
        re.compile(r"\bdropped_file\b|\bstatus: unlinked\b"),
        "the removed `dropped_file` kind (a file from the drop folder is an `inbox` item)",
    ),
    (re.compile(r"\bregister(?:_item|s)?\b|\bontology\.register\b"), "`register` (renamed `list`)"),
    (re.compile(r"\bpacks?\b", re.IGNORECASE), "`pack` (renamed `plugin`)"),
    (re.compile(r"^\s*children:", re.MULTILINE), "`children:` (a kind names its `parents:`)"),
    (re.compile(r"decided_by:\s*(?:owner|session)\b"), "`decided_by: owner|session` (`decided_by` links a person)"),
    # An old kind name is taught where it names the kind (`signal`, signal/<id>, type: signal), never as a plain
    # English word ("a confidence signal"), which every one of them also is.
    *(
        (re.compile(rf"`{old}s?`|(?<![\w/-]){old}/[\w-]|\btype:\s*['\"]?{old}\b"), f"`{old}` (renamed `{new}`)")
        for old, new in KERNEL_KIND_RENAMES.items()
    ),
    # "call" is an everyday word (a medium of a conversation, a tool call), so only the kind's own spellings count.
    (
        re.compile(r"`call`|\btype: call\b|\bcall\||\|call\b|\bCalls/|\brecorded_at\b"),
        "the kind `call` (renamed `conversation`, its `recorded_at` `started_at`)",
    ),
)


def removed_concepts(text: str) -> list[str]:
    """What in ``text`` still teaches a concept the design removed, one line each."""
    return [what for pattern, what in REMOVED_CONCEPTS if pattern.search(text)]


def legacy_marker(layout: VaultLayout) -> Path:
    """``.a2kay/pack.yml``: the vault marker before the pack -> plugin rename."""
    return layout.dot_a2kay / "pack.yml"


def rename_legacy_marker(layout: VaultLayout) -> bool:
    """Rename ``.a2kay/pack.yml`` to ``plugin.yml``; True when it renamed one. When both exist the new one wins."""
    old = legacy_marker(layout)
    if layout.plugin_marker.exists() or not old.is_file():
        return False
    old.rename(layout.plugin_marker)
    return True


@dataclass
class _Tally:
    """What one run changed, counted so the report is one sentence per step."""

    retyped: int = 0
    relinked: int = 0
    folders: int = 0
    kind_files: int = 0
    renamed_in_entities: dict[str, int] = field(default_factory=dict)
    renamed_in_ontology: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    owner_decisions: list[Path] = field(default_factory=list)
    to_review: list[str] = field(default_factory=list)
    children_inverted: set[str] = field(default_factory=set)
    decided_by_refreshed: bool = False


#: The vault format whose migration asks questions: a vault already in it is never asked again (ADR 0084).
STAGE_FORMAT = 11
#: The format whose research step asks (ADR 0085): a vault already in it is never asked about a research list again.
RESEARCH_FORMAT = 12
#: The format whose shipped-kind step asks about an edited kind copy that lacks what the kernel declares (ADR 0088).
KIND_FORMAT = 13


def migrate_vault(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    refresh_ontology: Collection[str] | None = None,
    answers: Mapping[str, Any] | None = None,
) -> list[Question]:
    """Run every step on the vault at ``layout``, calling ``say`` with a sentence for each that changed something.

    ``refresh_ontology`` names the shipped kinds whose edited copies are replaced too (empty: every one); ``None`` replaces none.
    ``answers`` are the owner's answers to questions an earlier run asked (ADR 0084). Returns the questions still open: while
    any is, the format is not stamped, so the vault stays a vault that has to be migrated.
    """
    recorded = read_format(layout.vault_root)
    inquiry = Inquiry(answers, active=recorded is None or recorded < STAGE_FORMAT)
    rename_kernel_kinds(layout, say)
    migrate_conversations(layout, say)
    tally = _Tally()
    _migrate_ontology(layout, tally)
    inquiry.active = recorded is None or recorded < KIND_FORMAT
    _refresh_shipped_kinds(layout, tally, refresh_ontology, inquiry)
    inquiry.active = recorded is None or recorded < STAGE_FORMAT
    split_constitution(layout, say)
    _refresh_seed_files(layout, tally, refresh_ontology)
    positions = migrate_kinds(layout, say)
    renamed = _active_field_renames(layout)
    for path in _entity_files(layout.vault_root):
        _migrate_entity_file(path, renamed, tally)
    _move_register_folders(layout.vault_root, tally)
    migrate_entities(layout, positions, say)
    migrate_written_ids(layout, say)
    _link_owner_decisions(layout, tally, say)
    if tally.kind_files or tally.retyped or tally.relinked or tally.folders:
        say(
            f"registers became lists: {tally.kind_files} kind file(s), {tally.retyped} entit(ies) retyped, "
            f"{tally.relinked} file(s) with links updated, {tally.folders} folder(s) moved"
        )
    for _kind, old, new, _prefix in FIELD_RENAMES:
        if old in tally.renamed_in_ontology or tally.renamed_in_entities.get(old):
            say(f"renamed the field {old} to {new} ({tally.renamed_in_entities.get(old, 0)} entit(ies)), so a field name has one type")
    if tally.children_inverted:
        say(f"kinds name their parents now: moved the children of {', '.join(sorted(tally.children_inverted))} into the child kind files")
    if tally.decided_by_refreshed:
        say("decision.decided_by is a required link to a person now (the kind file is updated)")
    for note in tally.notes:
        say(note)
    migrate_records(layout, say)
    migrate_observations(layout, say)
    migrate_provenance(layout, say)
    migrate_action_items(layout, say)
    migrate_speakers(layout, say)
    migrate_excerpts(layout, say)
    migrate_assessments(layout, say)
    migrate_stages(layout, say, inquiry)
    inquiry.active = recorded is None or recorded < RESEARCH_FORMAT
    migrate_research_projects(layout, say, inquiry)
    migrate_task_sources(layout, say)
    migrate_retired_commitments(layout, say)
    _job_copies(layout, say)
    for unused in inquiry.unused():
        say(f"answer {unused!r} matches no question of this run; it was not used")
    if inquiry.open:
        say(f"{len(inquiry.open)} question(s) open: the vault format is not recorded until they are answered")
        return inquiry.open
    _record_format(layout, say)
    return []


def _record_format(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """The last step, so a run that failed earlier leaves the vault unstamped: record the format this a2kay reads (ADR 0051)."""
    recorded = read_format(layout.vault_root)
    if recorded == VAULT_FORMAT:
        return
    say(f"vault format {recorded if recorded is not None else 'not recorded'} -> {VAULT_FORMAT} (.a2kay/vault-format.yml)")
    write_format(layout.vault_root)


@dataclass(frozen=True)
class MigrationPlan:
    """What a dry run found: the questions still open and, per way the copy destroys data, one sentence (empty: lossless)."""

    questions: list[Question]
    lossy: tuple[str, ...]

    @property
    def lossless(self) -> bool:
        return not self.lossy


def plan_migration(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    refresh_ontology: Collection[str] | None = None,
    answers: Mapping[str, Any] | None = None,
) -> list[Question]:
    """Run every step on a copy of the vault's notes and kind files, say what each would change and which files, and touch nothing."""
    return classify_migration(layout, say, refresh_ontology=refresh_ontology, answers=answers).questions


def classify_migration(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    refresh_ontology: Collection[str] | None = None,
    answers: Mapping[str, Any] | None = None,
) -> MigrationPlan:
    """:func:`plan_migration`, and the plan's class from comparing the copy with the original (``lossiness.py``)."""
    said: list[str] = []
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "vault"
        shutil.copytree(layout.vault_root, copy, ignore=_not_a_note_or_kind_file)
        # "Before" is the copy as made, not the live vault later: a file the server writes while the steps run is no removal (a2kay-usu5).
        before = _snapshot(copy)
        trial = type(layout).resolve(layout.instance, copy, layout.config_root)
        rename_legacy_marker(trial)

        def hear(sentence: str) -> None:
            said.append(sentence)
            say(sentence)

        open_questions = migrate_vault(trial, hear, refresh_ontology=refresh_ontology, answers=answers)
        after = _snapshot(copy)
    moves = [(rel, f"would remove {rel}") for rel in before.keys() - after.keys()]
    moves += [(rel, f"would write {rel}") for rel in after.keys() - before.keys()]
    moves += [(rel, f"would change {rel}") for rel in before.keys() & after.keys() if before[rel] != after[rel]]
    for rel, sentence in sorted(moves):
        say(sentence)
        if os.environ.get("A2KAY_MIGRATE_DIFF") and rel in before and rel in after:
            for row in difflib.unified_diff(
                before[rel].decode("utf-8", "replace").splitlines(),
                after[rel].decode("utf-8", "replace").splitlines(),
                "before",
                "after",
                lineterm="",
            ):
                say(f"    {row}")
    say("dry run: nothing was written" if moves or said else "dry run: nothing to migrate")
    return MigrationPlan(open_questions, tuple(lossy_signals(before, after)))


def _not_a_note_or_kind_file(folder: str, names: list[str]) -> set[str]:
    """What a dry run leaves out of its copy: git, and every file but a note, a kind file or a text attachment
    (a step reads a call's transcript attachment)."""
    inside = ".a2kay" in Path(folder).parts
    return {n for n in names if n == ".git" or (Path(folder, n).is_file() and not inside and not _kept(Path(folder, n)))}


def _kept(path: Path) -> bool:
    return path.suffix == ".md" or (is_attachment(path) and is_text_name(path.name))


def _snapshot(vault_root: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path in vault_root.rglob("*"):
        parts = path.relative_to(vault_root).parts
        if path.is_file() and ".git" not in parts and (path.suffix == ".md" or ".a2kay" in parts):
            found["/".join(parts)] = path.read_bytes()
    return found


# --- the job copies ----------------------------------------------------------------------


def job_copies(layout: VaultLayout) -> list[str]:
    """The files in the vault's ``.a2kay/jobs/`` that are copies of jobs a2kay runs from its own package: a bundled job's
    name or a retired one's. The owner's own jobs are not among them."""
    shipped = Path(str(files("a2kay.bootstrap"))) / "jobs"
    names = {p.stem for p in shipped.glob("*.py") if not p.name.startswith("_")} | set(RETIRED_JOBS)
    return sorted(f"{name}.py" for name in names if (layout.jobs_dir / f"{name}.py").is_file())


def _job_copies(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Remove the vault's copies of the jobs a2kay runs from its own package (ADR 0080); leave the owner's own jobs."""
    gone = job_copies(layout)
    for name in gone:
        (layout.jobs_dir / name).unlink()
    if gone:
        say(
            f"removed {len(gone)} job copy(ies) a2kay runs from its own package: {', '.join(n.removesuffix('.py') for n in gone)} "
            "(git keeps them). The job set changed, so job trust is cleared where no job of yours remains"
        )


# --- the shipped kind files ---------------------------------------------------------------


def _differences(vault: Any, shipped: Any, path: str = "") -> list[str]:
    """Where two parsed kind files differ, as dotted paths: ``fields.employer missing``, ``body changed``."""
    if isinstance(vault, dict) and isinstance(shipped, dict):
        mine, theirs = cast("dict[str, Any]", vault), cast("dict[str, Any]", shipped)
        out: list[str] = []
        for key in sorted(mine.keys() | theirs.keys(), key=str):
            here = f"{path}.{key}" if path else key
            if key not in mine:
                out.append(f"{here} missing")
            elif key not in theirs:
                out.append(f"{here} not shipped")
            else:
                out += _differences(mine[key], theirs[key], here)
        return out
    return [] if vault == shipped else [f"{path or 'the file'} changed"]


def _fields_by_name(doc: Any) -> Any:
    """A kind's ``fields`` list keyed by field name, so a difference reads ``fields.employer missing``, not ``fields changed``."""
    fields = cast("dict[str, Any]", doc).get("fields") if isinstance(doc, dict) else None
    if isinstance(fields, list) and all(isinstance(f, dict) and "name" in f for f in fields):
        return {**doc, "fields": {str(f["name"]): f for f in cast("list[dict[str, Any]]", fields)}}
    return doc


def _refresh_shipped_kinds(layout: VaultLayout, tally: _Tally, refresh: Collection[str] | None, inquiry: Inquiry) -> None:
    """Bring each shipped kind file the vault holds up to the shipped one; report the ones it leaves.

    Equal as parsed YAML: nothing to do. Different and unedited (the copy's digest is the ledger's, or is any version of the kind a2kay ever
    shipped, ``shipped_kinds.json``, ADR 0088): replaced.
    Different and edited or unknown: replaced only when ``refresh`` names its kind (or is empty), else reported and kept;
    when it also lacks something the shipped file declares, the owner is asked once (format 13) whether to replace it.
    """
    shipped = shipped_ontology(_installed_plugins(layout))
    ledger = read_ledger(layout)
    asked = set(refresh) if refresh is not None else None
    for kind in sorted(asked or ()):
        if kind == "constitution":
            tally.notes.append(
                "--refresh-ontology constitution: nothing to refresh; constitution.md holds only your own rules, and a2kay "
                "sends the kernel's from the version installed, always current (ADR 0056)"
            )
        elif f"{kind}.yml" not in shipped and kind != "prompt":
            tally.notes.append(f"--refresh-ontology {kind}: a2kay does not ship a kind of that name")
    for name, src in sorted(shipped.items()):
        copy = layout.ontology_dir / name
        if not copy.is_file() or (digest := kind_digest(copy)) == kind_digest(src):
            continue
        stale = digest is not None and (ledger.get(name) == digest or was_shipped(name, digest))
        named = asked is not None and (not asked or name.removesuffix(".yml") in asked)
        found = _differences(_fields_by_name(_load_plain(copy)), _fields_by_name(_load_plain(src))) or ["the file changed"]
        detail = "; ".join(found[:6]) + ("; ..." if len(found) > 6 else "")
        missing = [d for d in found if d.endswith(" missing")]
        if not (stale or named) and missing and inquiry.active:
            answer = inquiry.ask(
                Question(
                    f"kind-copy:{name.removesuffix('.yml')}",
                    f"ontology/{name}",
                    f"your ontology/{name} differs from the one this a2kay ships and lacks what it declares ({'; '.join(missing[:6])}), "
                    "so a write that needs it is refused. `refresh` replaces it with the shipped file (an edit of yours is lost; git "
                    "keeps it), `keep` leaves it as it is",
                    ("refresh", "keep"),
                )
            )
            named = answer == "refresh"
        if stale or named:
            atomic_write_text(copy, src.read_text(encoding="utf-8"))
            tally.notes.append(f"refreshed ontology/{name} from the one this a2kay ships ({detail})")
        else:
            tally.notes.append(
                f"kept ontology/{name} (differs from shipped: {detail}). It may be out of date or edited by you, so it was left as it is: "
                f"run `a2kay migrate --refresh-ontology {name.removesuffix('.yml')}` to replace it (an edit of yours is lost; git keeps it)"
            )
    record_shipped(layout, shipped)


def _refresh_seed_files(layout: VaultLayout, tally: _Tally, refresh: Collection[str] | None) -> None:
    """Bring the vault's ``constitution.md`` and ``prompt.md`` up to the shipped stubs when the vault has not edited them.

    Same ledger as the kind files. An edited seed is the owner's: an edited ``prompt.md`` is replaced only when ``refresh``
    names ``prompt`` (a bare ``--refresh-ontology`` does not), an edited ``constitution.md`` never; otherwise it is
    reported only if it still teaches a concept the design removed.
    """
    seeds = shipped_seeds()
    ledger = read_ledger(layout)
    asked = set(refresh or ()) & {"prompt"}
    for name, text in sorted(seeds.items()):
        copy = seed_path(layout, name)
        if not copy.is_file() or (digest := seed_digest(current := copy.read_text(encoding="utf-8"))) == seed_digest(text):
            continue
        if ledger.get(name) == digest or name.removesuffix(".md") in asked:
            atomic_write_text(copy, text)
            tally.notes.append(f"refreshed {name} from the one this a2kay ships")
        elif (stale := removed_concepts(current)) and name == "constitution.md":
            tally.notes.append(
                f"kept {name}: it still teaches {'; '.join(stale)}. It holds your own rules, so it was left as it is: edit it"
            )
        elif stale:
            tally.notes.append(
                f"kept {name}: it still teaches {'; '.join(stale)}. It is yours, so it was left as it is: "
                f"run `a2kay migrate --refresh-ontology {name.removesuffix('.md')}` to replace it with the shipped one "
                "(an edit of yours is lost; history keeps it)"
            )
    record_shipped_seeds(layout, seeds)


def _load_plain(path: Path) -> object:
    try:
        return _YAML_SAFE.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — an unreadable copy differs from the shipped file as a whole
        return None


# --- the ontology files ----------------------------------------------------------------


def _migrate_ontology(layout: VaultLayout, tally: _Tally) -> None:
    ontology = layout.ontology_dir
    if not ontology.is_dir():
        return
    for old, new in KIND_RENAMES.items():
        source, target = ontology / f"{old}.yml", ontology / f"{new}.yml"
        if not source.is_file():
            continue
        if target.exists():
            tally.notes.append(f"{source.name} is still there beside {target.name}: remove the old one by hand")
            continue
        source.rename(target)
        tally.kind_files += 1
    _add_new_kernel_kinds(layout, tally)
    docs: dict[Path, dict[str, Any]] = {}
    changed: set[Path] = set()
    for path in sorted(p for d in (ontology, layout.aspects_dir) if d.is_dir() for p in d.glob("*.yml")):
        doc = _load_doc(path)
        if doc is None:
            continue
        docs[path] = doc
        if _migrate_ontology_doc(doc, tally):
            changed.add(path)
    kinds = {str(doc["name"]): path for path, doc in docs.items() if path.parent == ontology and "name" in doc}
    changed |= _invert_children(docs, kinds, tally)
    changed |= _refresh_decided_by(docs, kinds, tally)
    for path in sorted(changed):
        buf = io.StringIO()
        _YAML.dump(docs[path], buf)
        atomic_write_text(path, buf.getvalue())


def _load_doc(path: Path) -> dict[str, Any] | None:
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return cast("dict[str, Any]", raw) if isinstance(raw, dict) else None


def _migrate_ontology_doc(doc: dict[str, Any], tally: _Tally) -> bool:
    """The register, list and field-rename steps on one kind document; whether it changed."""
    changed = _retarget_kinds(doc)
    if doc.get("name") == "list":
        changed = _ensure_bundled_field(doc, "list", "item_fields") or changed
    for kind, old, new, prefix in FIELD_RENAMES:
        if doc.get("name") == kind and _rename_declared_field(doc, old, new, prefix):
            tally.renamed_in_ontology.add(old)
            changed = True
    return changed


def _shipped(kind: str) -> Path:
    return cast("Path", files("a2kay.bootstrap") / "plugins" / "kernel" / "ontology" / f"{kind}.yml")


def _add_new_kernel_kinds(layout: VaultLayout, tally: _Tally) -> None:
    """Give a kernel vault each kind file the kernel gained since the vault was made (``org``, ``task``, ...).

    A vault that has the file keeps it (``_refresh_shipped_kinds`` brings an unedited copy up to date).
    """
    installed = _installed_plugins(layout)
    if "kernel" not in installed:
        return
    for name, source in sorted(shipped_ontology(installed).items()):
        target = layout.ontology_dir / name
        if target.exists():
            continue
        atomic_write_text(target, source.read_text(encoding="utf-8"))
        tally.notes.append(f"added the kind {name.removesuffix('.yml')}, which the kernel plugin now ships")


def _installed_plugins(layout: VaultLayout) -> list[str]:
    marker = _load_doc(layout.plugin_marker)
    installed = marker.get("installed") if marker else None
    return [str(name) for name in cast("list[Any]", installed)] if isinstance(installed, list) else []


def _invert_children(docs: dict[Path, dict[str, Any]], kinds: dict[str, Path], tally: _Tally) -> set[Path]:
    """Move each ``children:`` map into the ``parents:`` of the kinds it names; the paths of the documents that changed."""
    changed: set[Path] = set()
    for path, doc in sorted(docs.items()):
        declared = doc.get("children")
        if declared is None or path not in kinds.values():
            continue
        parent = str(doc["name"])
        for child in cast("dict[Any, Any]", declared) if isinstance(declared, dict) else ():
            child_path = kinds.get(KIND_RENAMES.get(str(child), str(child)))
            if child_path is None:
                continue
            held = docs[child_path].get("parents")
            parents = [str(p) for p in cast("list[Any]", held)] if isinstance(held, list) else []
            if parent not in parents:
                docs[child_path]["parents"] = _flow([*parents, parent])
                changed.add(child_path)
        del doc["children"]
        changed.add(path)
        tally.children_inverted.add(parent)
    return changed


def _flow(items: list[str]) -> CommentedSeq:
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()
    return seq


#: The values ``decided_by`` allowed before a decision named a person.
_OLD_DECIDED_BY_ENUM = ["owner", "session"]


def _refresh_decided_by(docs: dict[Path, dict[str, Any]], kinds: dict[str, Path], tally: _Tally) -> set[Path]:
    """Replace the decision's old ``decided_by`` enum with the shipped link to a person; report one the owner edited."""
    path = kinds.get("decision")
    fields = docs[path].get("fields") if path is not None else None
    if path is None or not isinstance(fields, list):
        return set()
    for i, spec in enumerate(fields):
        if not isinstance(spec, dict) or spec.get("name") != "decided_by":
            continue
        written = str(cast("dict[str, Any]", spec).get("type", ""))
        if written.startswith("link["):
            return set()
        shipped = _load_doc(_shipped("decision"))
        current = next((f for f in (shipped or {}).get("fields", ()) if f.get("name") == "decided_by"), None)
        if current is not None and written == "string" and list(spec.get("enum") or ()) == _OLD_DECIDED_BY_ENUM:
            fields[i] = current
            tally.decided_by_refreshed = True
            return {path}
        tally.notes.append(
            "decision.yml declares decided_by in a way of its own, so it was left as it is: "
            "a decision names a person now, `type: link[person]`, required"
        )
    return set()


def _retarget_kinds(doc: dict[str, Any]) -> bool:
    """Point every mention of the old kinds in one ontology document at the new ones; whether anything moved."""
    changed = False
    name = doc.get("name")
    if name in KIND_RENAMES:
        doc["name"] = KIND_RENAMES[name]
        changed = True
    for key in ("parents", "aspect_of"):
        values = cast("list[Any]", doc.get(key)) if isinstance(doc.get(key), list) else []
        for i, value in enumerate(values):
            if isinstance(value, str) and value in KIND_RENAMES:
                values[i] = KIND_RENAMES[value]
                changed = True
    for key in ("file_pattern", "root_pattern"):
        pattern = doc.get(key)
        if doc.get("name") == "list" and isinstance(pattern, str):
            renamed = pattern
            for old, new in _OLD_FOLDERS.items():
                renamed = renamed.replace(f"{old}/", f"{new}/")
            if renamed != pattern:
                doc[key] = renamed
                changed = True
    return _retarget_field_types(doc.get("fields")) or changed


def _retarget_field_types(fields: object) -> bool:
    changed = False
    for spec in fields if isinstance(fields, list) else ():
        if not isinstance(spec, dict):
            continue
        written = spec.get("type")
        if isinstance(written, str):
            moved = _OLD_KIND_WORDS.sub(lambda m: KIND_RENAMES[m.group(1)], written)
            if moved != written:
                spec["type"] = moved
                changed = True
        changed = _retarget_field_types(spec.get("fields")) or changed
    return changed


def _ensure_bundled_field(doc: dict[str, Any], kind: str, name: str) -> bool:
    """Add the field ``name`` the shipped ``kind`` declares when the vault's copy of the kind lacks it."""
    fields = doc.get("fields")
    if not isinstance(fields, list) or any(isinstance(f, dict) and f.get("name") == name for f in fields):
        return False
    shipped = cast(
        "dict[str, Any]",
        _YAML.load((files("a2kay.bootstrap") / "plugins" / "kernel" / "ontology" / f"{kind}.yml").read_text(encoding="utf-8")),
    )
    for spec in cast("list[dict[str, Any]]", shipped.get("fields") or []):
        if spec.get("name") == name:
            fields.append(spec)
            return True
    return False


def _rename_declared_field(doc: dict[str, Any], old: str, new: str, prefix: str) -> bool:
    for spec in cast("list[Any]", doc.get("fields") or []):
        if isinstance(spec, dict) and spec.get("name") == old and str(cast("dict[str, Any]", spec).get("type", "")).startswith(prefix):
            spec["name"] = new
            return True
    return False


def _active_field_renames(layout: VaultLayout) -> dict[str, tuple[str, str]]:
    """The field renames that entities follow: a kind's ontology file declares the new name, so its entities still hold the old one."""
    active: dict[str, tuple[str, str]] = {}
    for kind, old, new, _prefix in FIELD_RENAMES:
        path = layout.ontology_dir / f"{kind}.yml"
        if path.is_file() and re.search(rf"^\s*-?\s*name:\s*{new}\s*$", path.read_text(encoding="utf-8"), re.MULTILINE):
            active[kind] = (old, new)
    return active


# --- the entity files ------------------------------------------------------------------


def _entity_files(vault_root: Path) -> list[Path]:
    """Every markdown file outside a dot-folder (``.a2kay``, ``.git``): what a note or an entity can be."""
    return sorted(p for p in vault_root.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(vault_root).parts))


def _migrate_entity_file(path: Path, renamed: dict[str, tuple[str, str]], tally: _Tally) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    if "register" not in text and not renamed and "decision" not in text:
        return
    match = _FRONT.match(text)
    front, rest = (match.group(2), text[match.end() :]) if match else ("", text)
    head, tail = (match.group(1), match.group(3)) if match else ("", "")
    kind_match = _TYPE_LINE.search(front)
    kind = kind_match.group("kind") if kind_match else None

    new_front = front
    if kind in KIND_RENAMES and kind_match is not None:
        new_front = front[: kind_match.start("kind")] + KIND_RENAMES[kind] + front[kind_match.end("kind") :]
        tally.retyped += 1
    linked_front = _OLD_LINK.sub(_new_link, _OLD_BARE_REF.sub(_new_ref, new_front))
    linked_rest = _OLD_LINK.sub(_new_link, rest)
    if linked_front != new_front or linked_rest != rest:
        tally.relinked += 1
    new_front, new_rest = linked_front, linked_rest
    if kind in renamed:
        old, new = renamed[kind]
        swapped = re.sub(rf"^{re.escape(old)}:(?=[ \t]*\S)", f"{new}:", new_front, count=1, flags=re.MULTILINE)
        if swapped != new_front:
            new_front = swapped
            tally.renamed_in_entities[old] = tally.renamed_in_entities.get(old, 0) + 1
    if kind == "decision":
        _note_decider(path, new_front, tally)
    if (new_front, new_rest) != (front, rest):
        atomic_write_text(path, f"{head}{new_front}{tail}{new_rest}" if match else new_rest)


_DECIDED_BY = re.compile(r"^decided_by:[ \t]*(?P<value>[^\n]*?)[ \t]*$", re.MULTILINE)


def _note_decider(path: Path, front: str, tally: _Tally) -> None:
    """Sort a decision by who made it: the owner (to be linked), or no one yet (to be reviewed)."""
    found = _DECIDED_BY.search(front)
    value = str(found.group("value")).strip("'\"[] ").lower() if found else ""
    if value == "owner":
        tally.owner_decisions.append(path)
    elif value in {"", "session"}:
        tally.to_review.append(str(path))


def _new_link(match: re.Match[str]) -> str:
    return f"[[{KIND_RENAMES[match.group(1)]}/"


def _new_ref(match: re.Match[str]) -> str:
    return f"{KIND_RENAMES[match.group(1)]}/"


def _move_register_folders(vault_root: Path, tally: _Tally) -> None:
    """Rename each ``registers/<slug>`` folder that holds a list to ``lists/<slug>``, with everything in it."""
    for readme in sorted(vault_root.rglob("README.md")):
        rel = readme.relative_to(vault_root).parts
        if any(part.startswith(".") for part in rel) or len(rel) < 3 or rel[-3] not in _OLD_FOLDERS:
            continue
        folder = readme.parent
        held = _TYPE_LINE.search(readme.read_text(encoding="utf-8"))
        if held is None or held.group("kind") != "list":
            continue
        target_parent = folder.parent.with_name(_OLD_FOLDERS[folder.parent.name])
        target = target_parent / folder.name
        if target.exists():
            tally.notes.append(f"left {folder.relative_to(vault_root)}: {target.relative_to(vault_root)} exists; merge them by hand")
            continue
        target_parent.mkdir(exist_ok=True)
        folder.rename(target)
        tally.folders += 1
        if not any(folder.parent.iterdir()):
            folder.parent.rmdir()


# --- decisions name a person -------------------------------------------------------------

_OWNER_LINE = re.compile(r"^decided_by:[ \t]*['\"]?owner['\"]?[ \t]*$", re.MULTILINE)
_TITLE_LINE = re.compile(r"^(?:title|legal_name):[ \t]*['\"]?(?P<value>.*?)['\"]?[ \t]*$", re.MULTILINE)
_ID_LINE = re.compile(r"^id:[ \t]*['\"]?(?P<value>[^'\"\n]+?)['\"]?[ \t]*$", re.MULTILINE)
_PERSON_TYPE = re.compile(r"^type:[ \t]*['\"]?person['\"]?[ \t]*$", re.MULTILINE)


def _link_owner_decisions(layout: VaultLayout, tally: _Tally, say: Callable[[str], None]) -> None:
    """Point ``decided_by: owner`` at the owner's person, and report the decisions that still name no one.

    The owner is the person ``owner:`` names in ``.a2kay/config.yml``; failing that, the one person
    whose title is the profile's title or legal name. A session's decision, and one that names no
    one, stay as they are: they need a person, or to become an option, and only the owner can say which.
    """
    if tally.owner_decisions:
        found = _owner_of(layout)
        if found is None:
            say(
                f"{len(tally.owner_decisions)} decision(s) say decided_by: owner, and the owner's person is not known: "
                "set `owner: person/<slug>` in .a2kay/config.yml and run `a2kay migrate` again"
            )
        else:
            link, label = found
            for path in tally.owner_decisions:
                text = path.read_text(encoding="utf-8")
                atomic_write_text(path, _OWNER_LINE.sub(f"decided_by: '{link}'", text, count=1))
            say(f"linked {len(tally.owner_decisions)} decision(s) decided by the owner to {label}")
    if tally.to_review:
        shown = ", ".join(sorted(Path(p).relative_to(layout.vault_root).as_posix() for p in tally.to_review)[:10])
        more = f" and {len(tally.to_review) - 10} more" if len(tally.to_review) > 10 else ""
        say(
            f"{len(tally.to_review)} decision(s) to review: decided_by is session or missing, and a decision names a person. "
            f"Link one, or file the choice as an option or a question: {shown}{more}"
        )


def _configured_owner(layout: VaultLayout) -> str | None:
    """The ``owner:`` setting of ``.a2kay/config.yml`` (``person/<slug>``), if it holds a usable one."""
    path = config_path(layout.vault_root)
    if not path.is_file():
        return None
    try:
        raw: object = _YAML_SAFE.load(path.read_text(encoding="utf-8"))
    except YAMLError:
        return None
    named = cast("dict[str, object]", raw).get("owner") if isinstance(raw, dict) else None
    return named if isinstance(named, str) and re.fullmatch(r"person/[a-z0-9]+(?:-[a-z0-9]+)*", named) else None


def _owner_of(layout: VaultLayout) -> tuple[str, str] | None:
    """The owner's person as a link and as a label for the report, or ``None`` when it cannot be told."""
    named = _configured_owner(layout)
    if named is not None:
        return f"[[{named}]]", named
    profile = layout.vault_root / "Profile" / "me.md"
    if not profile.is_file():
        return None
    card = _FRONT.match(profile.read_text(encoding="utf-8"))
    titles = {str(m.group("value")).lower() for m in _TITLE_LINE.finditer(card.group(2))} - {""} if card else set()
    people: list[tuple[str, str | None]] = []
    for path in _entity_files(layout.vault_root):
        person = _FRONT.match(path.read_text(encoding="utf-8"))
        if person is None or not _PERSON_TYPE.search(person.group(2)):
            continue
        title = _TITLE_LINE.search(person.group(2))
        if title is not None and str(title.group("value")).lower() in titles:
            ident = _ID_LINE.search(person.group(2))
            people.append((str(title.group("value")), str(ident.group("value")) if ident else None))
    if len(people) != 1:
        return None
    title, ident = people[0]
    return (f"[[person/{ident}]]", f"person/{ident}") if ident else (f"[[{title}]]", f"the person {title}")

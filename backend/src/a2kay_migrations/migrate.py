from __future__ import annotations

import difflib
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML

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
from a2kay.core.vault.attachments import is_text_name
from a2kay.core.vault.vault_format import VAULT_FORMAT, read_format, write_format
from a2kay.core.vault.vault_paths import is_attachment
from a2kay_migrations.knowledge.assessments import migrate_assessments
from a2kay_migrations.knowledge.excerpts import migrate_excerpts
from a2kay_migrations.knowledge.observations import migrate_observations
from a2kay_migrations.knowledge.provenance import migrate_provenance
from a2kay_migrations.lossiness import lossy_signals
from a2kay_migrations.ontology.constitution import split_constitution
from a2kay_migrations.ontology.entity_files import active_field_renames as _active_field_renames
from a2kay_migrations.ontology.entity_files import entity_files as _entity_files
from a2kay_migrations.ontology.entity_files import migrate_entity_file as _migrate_entity_file
from a2kay_migrations.ontology.entity_files import move_register_folders as _move_register_folders
from a2kay_migrations.ontology.identity import migrate_entities, migrate_kinds, migrate_written_ids
from a2kay_migrations.ontology.kernel_kinds import KERNEL_KIND_RENAMES, rename_kernel_kinds
from a2kay_migrations.ontology.ontology_files import installed_plugins as _installed_plugins
from a2kay_migrations.ontology.ontology_files import migrate_ontology as _migrate_ontology
from a2kay_migrations.ontology.renames import FIELD_RENAMES
from a2kay_migrations.ontology.shipped_kinds import was_shipped
from a2kay_migrations.planning.owner_decisions import link_owner_decisions as _link_owner_decisions
from a2kay_migrations.planning.research_projects import migrate_research_projects
from a2kay_migrations.planning.retired_commitments import migrate_retired_commitments
from a2kay_migrations.planning.stages import migrate_stages
from a2kay_migrations.planning.task_sources import migrate_task_sources
from a2kay_migrations.questions import Inquiry, Question
from a2kay_migrations.recordings.action_items import migrate_action_items
from a2kay_migrations.recordings.conversations import migrate_conversations
from a2kay_migrations.recordings.records import migrate_records
from a2kay_migrations.recordings.speakers import migrate_speakers
from a2kay_migrations.tally import Tally

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping

    from a2kay.core.vault.layout import VaultLayout

_YAML_SAFE = YAML(typ="safe")


RETIRED_JOBS: tuple[str, ...] = ("extract_shared_sources", "profile_regen", "intro_regen")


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
    *(
        (re.compile(rf"`{old}s?`|(?<![\w/-]){old}/[\w-]|\btype:\s*['\"]?{old}\b"), f"`{old}` (renamed `{new}`)")
        for old, new in KERNEL_KIND_RENAMES.items()
    ),
    (
        re.compile(r"`call`|\btype: call\b|\bcall\||\|call\b|\bCalls/|\brecorded_at\b"),
        "the kind `call` (renamed `conversation`, its `recorded_at` `started_at`)",
    ),
)


def removed_concepts(text: str) -> list[str]:
    return [what for pattern, what in REMOVED_CONCEPTS if pattern.search(text)]


def legacy_marker(layout: VaultLayout) -> Path:
    return layout.dot_a2kay / "pack.yml"


def rename_legacy_marker(layout: VaultLayout) -> bool:
    old = legacy_marker(layout)
    if layout.plugin_marker.exists() or not old.is_file():
        return False
    old.rename(layout.plugin_marker)
    return True


STAGE_FORMAT = 11
RESEARCH_FORMAT = 12
KIND_FORMAT = 13


def migrate_vault(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    refresh_ontology: Collection[str] | None = None,
    answers: Mapping[str, object] | None = None,
) -> list[Question]:
    recorded = read_format(layout.vault_root)
    inquiry = Inquiry(answers, active=recorded is None or recorded < STAGE_FORMAT)
    rename_kernel_kinds(layout, say)
    migrate_conversations(layout, say)
    tally = Tally()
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
    answers: Mapping[str, object] | None = None,
) -> list[Question]:
    return classify_migration(layout, say, refresh_ontology=refresh_ontology, answers=answers).questions


def classify_migration(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    refresh_ontology: Collection[str] | None = None,
    answers: Mapping[str, object] | None = None,
) -> MigrationPlan:
    said: list[str] = []
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "vault"
        shutil.copytree(layout.vault_root, copy, ignore=_not_a_note_or_kind_file)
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


def job_copies(layout: VaultLayout) -> list[str]:
    shipped = Path(str(files("a2kay.bundled_jobs")))
    names = {p.stem for p in shipped.glob("*.py") if not p.name.startswith("_")} | set(RETIRED_JOBS)
    return sorted(f"{name}.py" for name in names if (layout.jobs_dir / f"{name}.py").is_file())


def _job_copies(layout: VaultLayout, say: Callable[[str], None]) -> None:
    gone = job_copies(layout)
    for name in gone:
        (layout.jobs_dir / name).unlink()
    if gone:
        say(
            f"removed {len(gone)} job copy(ies) a2kay runs from its own package: {', '.join(n.removesuffix('.py') for n in gone)} "
            "(git keeps them). The job set changed, so job trust is cleared where no job of yours remains"
        )


def _differences(vault: object, shipped: object, path: str = "") -> list[str]:
    if isinstance(vault, dict) and isinstance(shipped, dict):
        mine, theirs = cast("dict[str, object]", vault), cast("dict[str, object]", shipped)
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


def _fields_by_name(doc: object) -> object:
    if not isinstance(doc, dict):
        return doc
    mapping = cast("dict[str, object]", doc)
    fields = mapping.get("fields")
    if isinstance(fields, list) and all(isinstance(f, dict) and "name" in f for f in cast("list[object]", fields)):
        return {**mapping, "fields": {str(f["name"]): f for f in cast("list[dict[str, object]]", fields)}}
    return doc


def _refresh_shipped_kinds(layout: VaultLayout, tally: Tally, refresh: Collection[str] | None, inquiry: Inquiry) -> None:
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


def _refresh_seed_files(layout: VaultLayout, tally: Tally, refresh: Collection[str] | None) -> None:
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
    except Exception:  # noqa: BLE001
        return None

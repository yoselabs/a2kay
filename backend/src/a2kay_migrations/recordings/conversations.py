from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from a2kay.bootstrap.install import kind_digest, read_ledger
from a2kay_migrations.kind_rename import KindRenames, dump, load, notes, read, rename_kinds

if TYPE_CHECKING:
    from collections.abc import Callable

    from ruamel.yaml.comments import CommentedSeq

    from a2kay.core.vault.layout import VaultLayout

RENAMES = KindRenames(
    kinds={"call": "conversation"},
    root_folders={"Calls": ("call", "Conversations")},
    fields={"conversation": {"recorded_at": "started_at"}},
)
_ADDED_FIELDS = ("medium", "channel", "ended_at")
_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_DOC_OR_SOURCE = re.compile(r"^type:[ \t]*['\"]?(doc|source)['\"]?[ \t]*$", re.MULTILINE)
_TALK_TYPE = re.compile(
    r"^(?:doc|source)_type:[ \t]*.*\b(?:chat|thread|e-?mail|mail|messages?|dm|telegram|slack|whatsapp)\b", re.MULTILINE | re.IGNORECASE
)
_MAIL_FROM = re.compile(r"^From:[ \t]*\S", re.MULTILINE)
_MAIL_SUBJECT = re.compile(r"^Subject:", re.MULTILINE)


def migrate_conversations(layout: VaultLayout, say: Callable[[str], None]) -> None:
    tally = rename_kinds(layout, RENAMES)
    if tally.kind_files:
        say("the kind call is conversation now: ontology/call.yml -> conversation.yml")
        if added := _add_fields(layout):
            say(f"ontology/conversation.yml (edited by you) gained the fields {', '.join(added)}")
    if tally.changed and _record_takes_email(layout):
        say("ontology/record.yml (edited by you): a record's kind takes email now")
    if tally.retargeted:
        say(f"retargeted call to conversation in {', '.join(sorted(tally.retargeted))}")
    if tally.folders:
        say(f"moved {tally.folders} folder(s) holding {tally.files_moved} file(s) to Conversations/")
    if tally.retyped or tally.relinked or tally.fields_renamed:
        say(
            f"{tally.retyped} conversation(s) retyped, {tally.fields_renamed.get('recorded_at', 0)} recorded_at renamed started_at, "
            f"{tally.relinked} file(s) with links updated"
        )
    for record in tally.records:
        say(f"renamed call to conversation in {record}")
    for note in tally.notes:
        say(note)
    if tally.changed and (found := _look_like_conversations(layout.vault_root)):
        say(
            f"{len(found)} doc(s) or source(s) look like a chat or a mail thread; nothing was converted. Where several people "
            "talk in one, make it a conversation (medium chat or email) with the text as its transcript record; "
            "one mail we received stays a source:"
        )
        for rel in found:
            say(f"  looks like a conversation: {rel}")


def _shipped(kind: str) -> dict[str, object]:
    doc = load(Path(str(files("a2kay.bootstrap"))) / "plugins" / "kernel" / "ontology" / f"{kind}.yml")
    assert doc is not None  # noqa: S101
    return doc


def _specs(doc: dict[str, object]) -> list[dict[str, object]]:
    held = doc.get("fields")
    return [cast("dict[str, object]", f) for f in cast("list[object]", held) if isinstance(f, dict)] if isinstance(held, list) else []


def _add_fields(layout: VaultLayout) -> list[str]:
    path = layout.ontology_dir / "conversation.yml"
    doc = load(path) if path.is_file() else None
    if doc is None or not isinstance(doc.get("fields"), list):
        return []
    held = {str(f.get("name")) for f in _specs(doc)}
    shipped = {str(f["name"]): f for f in _specs(_shipped("conversation"))}
    added = [name for name in _ADDED_FIELDS if name not in held]
    for name in added:
        cast("CommentedSeq", doc["fields"]).append(shipped[name])
    if added:
        dump(path, doc)
    return added


def _record_takes_email(layout: VaultLayout) -> bool:
    path = layout.ontology_dir / "record.yml"
    if not path.is_file() or read_ledger(layout).get(path.name) == kind_digest(path):
        return False
    doc = load(path)
    kind = next((f for f in _specs(doc) if f.get("name") == "kind"), None) if doc is not None else None
    enum = kind.get("enum") if kind is not None else None
    if doc is None or not isinstance(enum, list) or "email" in enum:
        return False
    cast("list[object]", enum).append("email")
    dump(path, doc)
    return True


def _look_like_conversations(root: Path) -> list[str]:
    found: list[str] = []
    for path in notes(root):
        text = read(path)
        match = _FRONT.match(text or "")
        if text is None or match is None or not _DOC_OR_SOURCE.search(match["front"]):
            continue
        body = text[match.end() :]
        if _TALK_TYPE.search(match["front"]) or (_MAIL_FROM.search(body) and _MAIL_SUBJECT.search(body)):
            found.append(path.relative_to(root).as_posix())
    return found


__all__ = ["RENAMES", "migrate_conversations"]

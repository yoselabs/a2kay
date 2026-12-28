from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_markdown import Markdown

from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.excerpts import NameIndex

_MARKUP = ("[[", "](", "|")
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)\)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_OCCASION = "call|meeting|conversation|session|discussion|chat|thread|email|message|point|time|week|day|morning|afternoon"
_DEICTIC = re.compile(rf"\b(?:(?:this|that) (?:{_OCCASION})|they|here|there|today|tonight|next week|tomorrow|yesterday)\b", re.IGNORECASE)
_ESCAPED_QUOTE = re.compile(r'(?<!\\)\\"')
OBSERVATION_RULE = "observation tests, in order: act (who said, did or measured what, when), task, one point, new, bears; see intro"


@dataclass(frozen=True)
class PathLink:
    """A prose markdown link to a ``.md`` path: what it shows, where it points, where it is."""

    label: str
    target: str
    span: tuple[int, int]


def path_links(body: str) -> list[PathLink]:
    doc = Markdown(body)
    out: list[PathLink] = []
    for match in _MD_LINK.finditer(body):
        start = match.start()
        if (start > 0 and body[start - 1] == "!") or doc.is_code(start):
            continue
        target = match.group(2)
        path = target.split("#", 1)[0]
        if _SCHEME.match(target) or not path.lower().endswith(".md"):
            continue
        out.append(PathLink(label=match.group(1), target=target, span=(start, match.end())))
    return out


_QUOTED = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019')


_LOCAL_PATH = re.compile(r"(?<![\w/:.~])(?:~/|/(?:Users|home)/|[A-Za-z]:\\)[^\s)\]>\"'`]+")


def local_paths(text: str) -> list[str]:
    doc = Markdown(text)
    found = (m for m in _LOCAL_PATH.finditer(text) if not doc.is_code(m.start()))
    return list(dict.fromkeys(m.group(0).rstrip(".,;:!?") for m in found))


def _inside(path: str, vault: Path) -> bool:
    expanded = Path(path).expanduser()
    return expanded == vault or vault in expanded.parents


def local_path_findings(entity: Entity, names: NameIndex | None) -> list[Finding]:
    vault = names.vault if names is not None else None
    places = {"body": entity.body, **{k: v for k, v in entity.fields.items() if isinstance(v, str)}}
    out: list[Finding] = []
    for where, text in places.items():
        for path in local_paths(text):
            if vault is None or not _inside(path, vault):
                reason = f"{where}: {path} is a file on this machine outside the vault; file it as an entity"
                out.append(Finding("local_path_outside_vault", reason, field=where, facts={"path": path}))
    return out


def plain_quotes(body: str) -> str:
    if '\\"' not in body:
        return body
    doc = Markdown(body)
    out = body
    for m in reversed([m for m in _ESCAPED_QUOTE.finditer(body) if not doc.is_code(m.start())]):
        out = out[: m.start()] + '"' + out[m.end() :]
    return out


def standalone_findings(entity: Entity, schema: EntityType) -> list[Finding]:
    out: list[Finding] = []
    for spec in schema.fields:
        value = entity.fields.get(spec.name)
        if not spec.standalone or not isinstance(value, str):
            continue
        own = _QUOTED.sub(" ", value)
        words = sorted({m.group(0).lower() for m in _DEICTIC.finditer(own)})
        if words:
            reason = (
                f"{spec.name}: {value!r} leans on where it was said ({', '.join(words)}); "
                f"name who and what, and give the date, so it reads alone ({OBSERVATION_RULE})"
            )
            out.append(Finding("unresolved_deictic", reason, field=spec.name, facts={"words": words}))
    return out


def title_findings(entity: Entity) -> list[Finding]:
    title = entity.title or ""
    marks = [mark for mark in _MARKUP if mark in title]
    if not marks:
        return []
    plain = Markdown(title).replace_wikilinks(lambda link: link.display).text if "[[" in title else title
    reason = f"title: {title!r} holds link markup ({' '.join(marks)}); a title is plain text — write {plain.replace('|', ' ')!r}"
    return [Finding("title_markup", reason, field="title")]

"""The rules read off one entity's own text: a title's markup, a deictic statement, a path to a file, an escaped quote."""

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
#: ``[label](target)`` — a markdown link. Images (``![…]``) are excluded by the caller.
_MD_LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)\)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
#: What makes a statement lean on where it was said (ADR 0055): a pronoun or a date relative to the occasion.
#: ``this``/``that`` count only before a noun that points at the occasion; alone they are mostly relative
#: pronouns ("gates that decide") and no sign the sentence leans on its record.
_OCCASION = "call|meeting|conversation|session|discussion|chat|thread|email|message|point|time|week|day|morning|afternoon"
_DEICTIC = re.compile(rf"\b(?:(?:this|that) (?:{_OCCASION})|they|here|there|today|tonight|next week|tomorrow|yesterday)\b", re.IGNORECASE)
#: A backslash-quote whose backslash is not itself escaped.
_ESCAPED_QUOTE = re.compile(r'(?<!\\)\\"')
#: The five tests of an observation, in one line, for the refusals and warnings that apply them (a2kay-ba8o.52).
#: The whole rule is in ``intro(kinds=["observation"])``.
OBSERVATION_RULE = "observation tests, in order: act (who said, did or measured what, when), task, one point, new, bears; see intro"


@dataclass(frozen=True)
class PathLink:
    """A prose markdown link to a ``.md`` path: what it shows, where it points, where it is."""

    label: str
    target: str
    span: tuple[int, int]


def path_links(body: str) -> list[PathLink]:
    """Every markdown link in prose whose target is a ``.md`` path, not a URL."""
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


#: A quotation: straight double quotes, or curly double or single ones. A lone straight ``'`` is an apostrophe
#: (``isn't``) and opens nothing; an unclosed quote is not a quotation.
_QUOTED = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019')


#: A home-relative (``~/…``), POSIX user-directory (``/Users/…``, ``/home/…``) or Windows drive (``C:\…``) path in prose.
#: A word character, ``/`` or ``:`` before it means it is the tail of a URL or a longer path, not a path of its own.
_LOCAL_PATH = re.compile(r"(?<![\w/:.~])(?:~/|/(?:Users|home)/|[A-Za-z]:\\)[^\s)\]>\"'`]+")


def local_paths(text: str) -> list[str]:
    """Each local file path ``text`` names in prose (a code span or fenced block is never read), trailing punctuation dropped."""
    doc = Markdown(text)
    found = (m for m in _LOCAL_PATH.finditer(text) if not doc.is_code(m.start()))
    return list(dict.fromkeys(m.group(0).rstrip(".,;:!?") for m in found))


def _inside(path: str, vault: Path) -> bool:
    expanded = Path(path).expanduser()
    return expanded == vault or vault in expanded.parents


def local_path_findings(entity: Entity, names: NameIndex | None) -> list[Finding]:
    """``local_path_outside_vault``: the body or a text field names a file on the writer's machine outside the
    vault (``~/Documents/Agents/Claude/x.md``). It may never have migrated, and no reader can follow it. Warn, never refuse."""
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
    """``body`` with each ``\\"`` outside code written as ``"``: an agent whose encoder escaped twice leaves the
    backslash in the text, and the one fix is to drop it (ADR 0072). Code is the author's and stays. Idempotent;
    an escaped backslash before a quote (``\\\\"``) is a backslash, not an escape."""
    if '\\"' not in body:
        return body
    doc = Markdown(body)
    out = body
    for m in reversed([m for m in _ESCAPED_QUOTE.finditer(body) if not doc.is_code(m.start())]):
        out = out[: m.start()] + '"' + out[m.end() :]
    return out


def standalone_findings(entity: Entity, schema: EntityType) -> list[Finding]:
    """``unresolved_deictic``: a ``standalone`` field's text holds a pronoun or a relative date, so it reads
    right only beside the record it came from. Advice: the write lands and is told what to name."""
    out: list[Finding] = []
    for spec in schema.fields:
        value = entity.fields.get(spec.name)
        if not spec.standalone or not isinstance(value, str):
            continue
        own = _QUOTED.sub(" ", value)  # what is quoted is someone's word, not the author's context
        words = sorted({m.group(0).lower() for m in _DEICTIC.finditer(own)})
        if words:
            reason = (
                f"{spec.name}: {value!r} leans on where it was said ({', '.join(words)}); "
                f"name who and what, and give the date, so it reads alone ({OBSERVATION_RULE})"
            )
            out.append(Finding("unresolved_deictic", reason, field=spec.name, facts={"words": words}))
    return out


def title_findings(entity: Entity) -> list[Finding]:
    """``title_markup``: a title is plain text. A missing title is the kind's ``required_field``."""
    title = entity.title or ""
    marks = [mark for mark in _MARKUP if mark in title]
    if not marks:
        return []
    plain = Markdown(title).replace_wikilinks(lambda link: link.display).text if "[[" in title else title
    reason = f"title: {title!r} holds link markup ({' '.join(marks)}); a title is plain text — write {plain.replace('|', ' ')!r}"
    return [Finding("title_markup", reason, field="title")]

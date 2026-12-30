from __future__ import annotations

import posixpath
import re
from collections import Counter
from io import StringIO
from operator import itemgetter
from typing import TYPE_CHECKING, cast
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from any_markdown import Markdown, WikiLink
from pydantic import ValidationError
from ruamel.yaml.error import YAMLError

from a2kay.core.uri import canonical_id, resolution_key
from a2kay.core.vault.vault_config import VaultConfig, config_path

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.services.files.reid.model import ReidPlan, Vault

from a2kay.services.files.reid.place import substitute
from a2kay.services.files.reid.scan import FRONT, SAFE

_REF_SETTINGS = ("root",)


_LINK = re.compile(r"\[\[(?P<target>[^\[\]|#\n\\]*?)(?P<rest>(?:\\?\||#)[^\[\]]*)?\]\]")
_LABEL = re.compile(r"^(?P<head>[^|]*?)(?P<pipe>\\?\|)(?P<label>.*)$", re.DOTALL)
_BARE_VALUE = re.compile(
    r"^(?P<pre>[ \t]*(?:-[ \t]+|[\w.-]+:[ \t]+))(?P<q>['\"]?)(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9._-]+)(?P=q)"
    r"(?P<post>[ \t]*(?:#.*)?)$",
    re.MULTILINE,
)
_URI = re.compile(r"kay://entity/(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9_])?)")


class Rewriter:
    def __init__(self, renames: Mapping[str, str]) -> None:
        self._new_of = {(old.split("/", 1)[0], old.split("/", 1)[1]): new.split("/", 1)[1] for old, new in renames.items()}
        self._bare_olds: dict[str, list[str]] = {}
        for old in renames:
            self._bare_olds.setdefault(old.split("/", 1)[1], []).append(old)
        self.bare_hit: set[str] = set()
        self.count = 0

    def new_id(self, type_: str, id_: str) -> str | None:
        return self._new_of.get((type_.strip(), canonical_id(id_.strip())))

    def text(self, text: str) -> tuple[str, int]:
        self.count = 0
        head = FRONT.match(text)
        cut = 0 if head is None else head.end()
        front = _LINK.sub(self._link, text[:cut]) if "[[" in text[:cut] else text[:cut]
        front = _URI.sub(self._uri, self.values(front)) if front else front
        return front + self._body(text[cut:]), self.count

    def occurrences(self, text: str) -> list[tuple[str, int, int, str]]:
        head = FRONT.match(text)
        cut = 0 if head is None else head.end()
        found: list[tuple[str, int, int, str]] = []

        def add(target: str, start: int, end: int, replacement: str) -> None:
            if any(start < stop and end > begin for _, begin, stop, _ in found):
                return
            key = target.removeprefix("kay://entity/")
            found.append((resolution_key(key), start, end, replacement))

        for match in _LINK.finditer(text[:cut]):
            replacement, _ = self.text(match[0])
            add(match["target"], match.start(), match.end(), replacement)
        for match in _BARE_VALUE.finditer(text[:cut]):
            add(f"{match['type']}/{match['id']}", match.start(), match.end(), self.values(match[0]))
        body = Markdown(text[cut:])
        for link in body.wikilinks:
            match = _LINK.fullmatch(link.text)
            if match is not None:
                replacement, _ = self.text(link.text)
                add(match["target"], cut + link.span[0], cut + link.span[1], replacement)
        for match in _URI.finditer(text):
            if match.start() < cut or not body.is_code(match.start() - cut):
                add(f"{match['type']}/{match['id']}", match.start(), match.end(), self._uri(match))
        return sorted(found, key=itemgetter(1))

    def _body(self, body: str) -> str:
        if "kay://entity/" in body:
            doc = Markdown(body)
            body = _URI.sub(lambda m: m[0] if doc.is_code(m.start()) else self._uri(m), body)
        if "[[" not in body:
            return body
        return Markdown(body).replace_wikilinks(self._wikilink).text

    def _wikilink(self, link: WikiLink) -> str:
        match = _LINK.fullmatch(link.text)
        return link.text if match is None else self._link(match)

    def values(self, text: str) -> str:
        return _BARE_VALUE.sub(self._value, text)

    def _link(self, match: re.Match[str]) -> str:
        target = match["target"].strip()
        if "/" not in target:
            self.bare_hit.update(self._bare_olds.get(canonical_id(target), ()))
            return match[0]
        type_, _, id_ = target.partition("/")
        renamed = self.new_id(type_, id_)
        if renamed is None:
            return match[0]
        self.count += 1
        return f"[[{type_.strip()}/{renamed}{_relabel(match['rest'] or '', type_.strip(), id_.strip(), renamed)}]]"

    def _value(self, match: re.Match[str]) -> str:
        renamed = self.new_id(match["type"], match["id"])
        if renamed is None:
            return match[0]
        self.count += 1
        return f"{match['pre']}{match['q']}{match['type']}/{renamed}{match['q']}{match['post']}"

    def _uri(self, match: re.Match[str]) -> str:
        renamed = self.new_id(match["type"], match["id"])
        if renamed is None:
            return match[0]
        self.count += 1
        return f"kay://entity/{match['type']}/{renamed}"


def rewrite(seen: Vault, plan: ReidPlan, problems: list[str]) -> None:
    rewriter = Rewriter(plan.renames)
    for rel, text in seen.texts.items():
        out, count = rewriter.text(text)
        if out != text:
            plan.texts[rel] = out
            plan.rewrites[rel] = count
    plan.aliases = {plan.renames[old]: [old.split("/", 1)[1]] for old in sorted(rewriter.bare_hit)}
    _rewrite_config(seen.root, plan, rewriter, problems)


def _relabel(rest: str, type_: str, old_id: str, new_id: str) -> str:
    if not rest:
        return ""
    match = _LABEL.match(rest)
    if match is None:
        return rest
    label = match["label"].strip()
    if label == f"{type_}/{old_id}":
        replacement = f"{type_}/{new_id}"
    elif label == old_id or canonical_id(label) == canonical_id(old_id):
        replacement = new_id
    else:
        replacement = _retoken(match["label"], type_, old_id, new_id)
        if replacement == match["label"]:
            return rest
        return f"{match['head']}{match['pipe']}{replacement}"
    return f"{match['head']}{match['pipe']}{replacement}"


def _retoken(label: str, type_: str, old_id: str, new_id: str) -> str:
    bare_ok = not old_id.isdigit()
    token = re.compile(rf"(?<![\w./-])(?:(?P<type>{re.escape(type_)})/)?(?P<id>[A-Za-z0-9_](?:[\w.-]*[A-Za-z0-9_])?)(?![\w-])")

    def swap(m: re.Match[str]) -> str:
        if canonical_id(m["id"]) != canonical_id(old_id) or (m["type"] is None and not bare_ok):
            return m[0]
        return f"{type_}/{new_id}" if m["type"] else new_id

    return token.sub(swap, label)


def _rewrite_config(vault: Path, plan: ReidPlan, rewriter: Rewriter, problems: list[str]) -> None:
    path = config_path(vault)
    if not path.is_file():
        return
    rel = path.relative_to(vault).as_posix()
    text = path.read_text(encoding="utf-8")
    rewriter.count = 0
    out = rewriter.values(text)
    if out == text:
        return
    try:
        raw = cast("dict[str, object]", SAFE.load(StringIO(out)) or {})
        VaultConfig.model_validate({k: raw[k] for k in _REF_SETTINGS if k in raw})
    except (YAMLError, ValidationError) as exc:
        problems.append(f"{rel}: the renamed id would make the settings invalid ({exc})")
        return
    plan.texts[rel] = out
    plan.rewrites[rel] = rewriter.count


_ATTACHMENT_LINK = re.compile(r"(?<=\]\()(<[^>\n]*>|[^\s)]+)")


def attachment_links(text: str, source: str, destination: str, moves: list[tuple[str, str]], *, base: str = "") -> str:
    head = FRONT.match(text)
    cut = head.end() if head else 0
    body = Markdown(text[cut:])
    base_head = FRONT.match(base)
    base_cut = base_head.end() if base_head else 0
    base_body = Markdown(base[base_cut:])
    preserved = Counter(
        match[0] for match in _ATTACHMENT_LINK.finditer(base) if match.start() < base_cut or not base_body.is_code(match.start() - base_cut)
    )

    def replace(match: re.Match[str]) -> str:
        if match.start() >= cut and body.is_code(match.start() - cut):
            return match[0]
        if preserved[match[0]]:
            preserved[match[0]] -= 1
            return match[0]
        raw = match[0]
        angled = raw.startswith("<")
        url = urlsplit(raw[1:-1] if angled else raw)
        if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
            return raw
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(url.path)))
        if "/attachments/" not in target and ".attachments/" not in target:
            return raw
        moved = substitute(moves, target)
        relative = posixpath.relpath(moved, posixpath.dirname(destination) or ".")
        if target == moved and posixpath.dirname(source) == posixpath.dirname(destination):
            return raw
        if "%" in url.path:
            relative = quote(relative, safe="/.-_~")
        rewritten = urlunsplit(("", "", relative, url.query, url.fragment))
        return f"<{rewritten}>" if angled else rewritten

    return _ATTACHMENT_LINK.sub(replace, text)


def rewrite_attachment_moves(seen: Vault, plan: ReidPlan) -> None:
    moves = [(move.old, move.new) for move in plan.moves]
    for rel, original in seen.texts.items():
        text = plan.texts.get(rel, original)
        rewritten = attachment_links(text, rel, substitute(moves, rel), moves)
        if rewritten != text:
            plan.texts[rel] = rewritten
            plan.rewrites[rel] = plan.rewrites.get(rel, 0) + 1

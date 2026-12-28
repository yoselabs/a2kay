"""The spellings of a reference, rewritten for every renamed id."""

from __future__ import annotations

import re
from io import StringIO
from typing import TYPE_CHECKING, cast

from any_markdown import Markdown, WikiLink
from pydantic import ValidationError
from ruamel.yaml.error import YAMLError

from a2kay.core.uri import canonical_id
from a2kay.core.vault.vault_config import VaultConfig, config_path

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.services.files.reid.model import ReidPlan, Vault

from a2kay.services.files.reid.scan import FRONT, SAFE

#: The settings of ``.a2kay/config.yml`` that hold an entity reference.
_REF_SETTINGS = ("root",)


#: Any wikilink: its target (up to a pipe or a section), then the rest (``|label``, ``\|label``, ``#section|label``).
_LINK = re.compile(r"\[\[(?P<target>[^\[\]|#\n\\]*?)(?P<rest>(?:\\?\||#)[^\[\]]*)?\]\]")
_LABEL = re.compile(r"^(?P<head>[^|]*?)(?P<pipe>\\?\|)(?P<label>.*)$", re.DOTALL)
#: A frontmatter or config value that is exactly one ``type/id`` (quoted or not).
_BARE_VALUE = re.compile(
    r"^(?P<pre>[ \t]*(?:-[ \t]+|[\w.-]+:[ \t]+))(?P<q>['\"]?)(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9._-]+)(?P=q)"
    r"(?P<post>[ \t]*(?:#.*)?)$",
    re.MULTILINE,
)
_URI = re.compile(r"kay://entity/(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9_])?)")


class Rewriter:
    """The spellings of a reference, rewritten for every renamed id, counting what it changed."""

    def __init__(self, renames: Mapping[str, str]) -> None:
        self._new_of = {(old.split("/", 1)[0], old.split("/", 1)[1]): new.split("/", 1)[1] for old, new in renames.items()}
        self._bare_olds: dict[str, list[str]] = {}
        for old in renames:
            self._bare_olds.setdefault(old.split("/", 1)[1], []).append(old)
        #: Old ids some note links without a type (``[[old]]``).
        self.bare_hit: set[str] = set()
        self.count = 0

    def new_id(self, type_: str, id_: str) -> str | None:
        """The id ``type_/id_`` is renamed to, or ``None`` when it is not."""
        return self._new_of.get((type_.strip(), canonical_id(id_.strip())))

    def text(self, text: str) -> tuple[str, int]:
        """``text`` with every reference rewritten, and how many that was."""
        self.count = 0
        head = FRONT.match(text)
        cut = 0 if head is None else head.end()
        front = _LINK.sub(self._link, text[:cut]) if "[[" in text[:cut] else text[:cut]
        front = _URI.sub(self._uri, self.values(front)) if front else front
        return front + self._body(text[cut:]), self.count

    def _body(self, body: str) -> str:
        """``body`` with its real links and addresses rewritten; a code span or fence documents the syntax, so it stays."""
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
        """``text`` with each line whose whole value is a renamed ``type/id`` rewritten."""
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
    """Rewrite every reference in every note, in one pass; collect the aliases a bare link asks for."""
    rewriter = Rewriter(plan.renames)
    for rel, text in seen.texts.items():
        out, count = rewriter.text(text)
        if out != text:
            plan.texts[rel] = out
            plan.rewrites[rel] = count
    plan.aliases = {plan.renames[old]: [old.split("/", 1)[1]] for old in sorted(rewriter.bare_hit)}
    _rewrite_config(seen.root, plan, rewriter, problems)


def _relabel(rest: str, type_: str, old_id: str, new_id: str) -> str:
    """The ``#section`` and ``|label`` after a rewritten target; a label that spelled the old id spells the new one."""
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
    """``label`` with the old id swapped for the new one wherever it stands as a whole token.

    ``type/old`` always counts. A bare ``old`` counts only when the id is not all digits: a
    number in prose ("step 3") is far likelier a number than a reference to ``project/3``.
    """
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

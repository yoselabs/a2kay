from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast, overload

from any_markdown import parse_one

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import EntityURI, parse_anchor
from a2kay.core.uri import parse as parse_uri

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence

    from a2kay.core.schema import FieldSpec

_DISPLAY_UNSAFE = str.maketrans({"|": " ", "[": " ", "]": " "})


@dataclass(frozen=True)
class Link:
    """One link field value: what it names, and the text it is shown with."""

    ref: EntityURI | None
    text: str
    bare: bool = field(default=False, compare=False)

    @property
    def anchor(self) -> str:
        return f"{self.ref.type}/{self.ref.id}" if self.ref is not None else self.text

    @property
    def stored(self) -> str:
        return self.anchor if self.bare else render_link(self)


def render_link(link: Link) -> str:
    if link.ref is None:
        return f"[[{link.text}]]"
    display = " ".join(link.text.translate(_DISPLAY_UNSAFE).split())
    anchor = f"{link.ref.type}/{link.ref.id}"
    return f"[[{anchor}|{display}]]" if display else f"[[{anchor}]]"


def _named(text: str, kinds: Collection[str]) -> EntityURI | None:
    try:
        address = parse_uri(text) if text.startswith("kay://") else parse_anchor(text)
    except InvalidArgumentError:
        return None
    return address if address.type in kinds else None


def _from_text(text: str, kinds: Collection[str], *, bare: bool, display: str | None = None) -> Link | None:
    text = text.strip()
    if not text:
        return None
    address = _named(text, kinds)
    if address is None:
        return Link(ref=None, text=text, bare=bare)
    return Link(ref=address, text=(display or "").strip(), bare=bare)


def parse_link(raw: object, kinds: Collection[str]) -> Link | None:
    if isinstance(raw, Link):
        return raw
    if isinstance(raw, str):
        return _from_string(raw, kinds)
    if isinstance(raw, list):
        items = cast("list[object]", raw)
        if len(items) == 1 and isinstance(items[0], str) and "[" not in items[0]:
            return _from_text(items[0], kinds, bare=False)
        return None
    if isinstance(raw, dict):
        return _from_mapping(cast("Mapping[str, object]", raw), kinds)
    return None


def _from_string(raw: str, kinds: Collection[str]) -> Link | None:
    stripped = raw.strip()
    if "[[" not in stripped and "]]" not in stripped:
        return _from_text(stripped, kinds, bare=True)
    wikilink = parse_one(stripped)
    if wikilink is None or not wikilink.anchor.strip():
        return None
    return _from_text(wikilink.anchor, kinds, bare=False, display=wikilink.name)


def _from_mapping(raw: Mapping[str, object], kinds: Collection[str]) -> Link | None:
    ref, title = raw.get("ref"), raw.get("title")
    title_text = title.strip() if isinstance(title, str) else ""
    if isinstance(ref, str) and ref.strip():
        address = _named(ref.strip(), kinds)
        return None if address is None else Link(ref=address, text=title_text)
    if ref is None and title_text:
        return Link(ref=None, text=title_text)
    return None


def _parse_value(raw: object, spec: FieldSpec, kinds: Collection[str]) -> object:
    if not spec.is_list:
        link = parse_link(raw, kinds)
        if link is None and isinstance(raw, list):
            items = cast("list[object]", raw)
            link = parse_link(items[0], kinds) if len(items) == 1 and isinstance(items[0], list) else None
        return raw if link is None else link
    if not isinstance(raw, list):
        link = parse_link(raw, kinds)
        return raw if link is None else link
    out: list[object] = []
    for item in cast("list[object]", raw):
        link = parse_link(item, kinds)
        out.append(item if link is None else link)
    return out


if TYPE_CHECKING:
    FieldFn = Callable[[object, FieldSpec, str, Mapping[str, object]], object]
    LinkFn = Callable[[Link, FieldSpec, str, Mapping[str, object]], object]


def map_fields(specs: Sequence[FieldSpec], values: Mapping[str, object], fn: FieldFn, path: str = "") -> dict[str, object]:
    out = dict(values)
    for spec in specs:
        raw = out.get(spec.name)
        if raw is None:
            continue
        where = f"{path}{spec.name}"
        if spec.link_target is not None:
            out[spec.name] = fn(raw, spec, where, values)
        elif spec.node_kind is not None and spec.fields and isinstance(raw, list):
            sub = spec.fields
            out[spec.name] = [
                map_fields(sub, cast("Mapping[str, object]", item), fn, f"{where}.{i}.") if isinstance(item, dict) else item
                for i, item in enumerate(cast("list[object]", raw))
            ]
        elif spec.type == "object" and spec.fields and isinstance(raw, dict):
            out[spec.name] = map_fields(spec.fields, cast("Mapping[str, object]", raw), fn, f"{where}.")
    return out


def map_links(specs: Sequence[FieldSpec], values: Mapping[str, object], fn: LinkFn) -> dict[str, object]:

    def each(raw: object, spec: FieldSpec, where: str, holder: Mapping[str, object]) -> object:
        if isinstance(raw, list):
            return [fn(v, spec, where, holder) if isinstance(v, Link) else v for v in cast("list[object]", raw)]
        return fn(raw, spec, where, holder) if isinstance(raw, Link) else raw

    return map_fields(specs, values, each)


def parse_link_fields(specs: Sequence[FieldSpec], fields: Mapping[str, object], kinds: Collection[str]) -> dict[str, object]:
    return map_fields(specs, fields, lambda raw, spec, _where, _holder: _parse_value(raw, spec, kinds))


@overload
def render_link_fields(value: dict[str, object]) -> dict[str, object]: ...
@overload
def render_link_fields(value: object) -> object: ...
def render_link_fields(value: object) -> object:
    if isinstance(value, Link):
        return value.stored
    if isinstance(value, dict):
        mapping = cast("dict[str, object]", value)
        rendered = {k: render_link_fields(v) for k, v in mapping.items()}
        return value if all(rendered[k] is mapping[k] for k in mapping) else rendered
    if isinstance(value, list):
        items = cast("list[object]", value)
        rendered_items = [render_link_fields(v) for v in items]
        return value if all(a is b for a, b in zip(rendered_items, items, strict=True)) else rendered_items
    return value


def iter_links(specs: Sequence[FieldSpec], values: Mapping[str, object], path: str = "") -> Iterable[tuple[str, FieldSpec, object]]:
    for spec in specs:
        raw = values.get(spec.name)
        if raw is None:
            continue
        where = f"{path}{spec.name}"
        if spec.link_target is not None:
            items: list[object] = list(cast("list[object]", raw)) if isinstance(raw, list) else [raw]
            for item in items:
                yield where, spec, item
        elif spec.node_kind is not None and spec.fields and isinstance(raw, list):
            for i, item in enumerate(cast("list[object]", raw)):
                if isinstance(item, dict):
                    yield from iter_links(spec.fields, cast("Mapping[str, object]", item), f"{where}.{i}.")
        elif spec.type == "object" and spec.fields and isinstance(raw, dict):
            yield from iter_links(spec.fields, cast("Mapping[str, object]", raw), f"{where}.")


__all__ = ["Link", "iter_links", "map_fields", "map_links", "parse_link", "parse_link_fields", "render_link", "render_link_fields"]

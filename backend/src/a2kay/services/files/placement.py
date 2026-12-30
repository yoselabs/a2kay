from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from a2kay.core.files.file_pattern import PatternError
from a2kay.core.ids import dated_folder
from a2kay.core.schema import require_type
from a2kay.core.typed_errors import InternalError, InvalidArgumentError, NotFoundError
from a2kay.core.uri import EntityURI
from a2kay.core.vault.slug import word_slugify
from a2kay.core.vault_placement import PARENT_PATH

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore

_DATE_ID_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?![0-9-])")


RETIRED_IDS = ".a2kay/retired-ids.json"


class EntityPlacement:
    def __init__(self, vault: Path, ontology: OntologyStore, graph: GraphReads) -> None:
        self._vault = vault
        self._ontology = ontology
        self._graph = graph

    def path_for(self, schema: EntityType, args: dict[str, object]) -> Path:
        try:
            return self._vault / schema.placement.path_for(args)
        except PatternError as exc:
            msg = f"placement_arg_invalid: {schema.name} is placed at {schema.placement.pattern}; {exc}"
            raise InvalidArgumentError(msg, details={"argument": "args", "value": {k: str(v) for k, v in args.items()}}) from exc

    def existing_path(self, type_: str, id_: str) -> Path:
        return resolve_entity_path(self._vault, self._ontology.schemas, self._graph, type_, id_)

    def rel(self, path: Path) -> str:
        return str(path.relative_to(self._vault))

    def parent_path_of(self, parent: EntityURI | None) -> str:
        if parent is None:
            msg = "this type requires a parent (file_pattern uses {parent_path})"
            raise InvalidArgumentError(msg, details={"argument": "parent"})
        node = self._graph.get_node(str(parent))
        if node is None or node.path is None:
            msg = f"parent not found: {parent}"
            raise NotFoundError(msg, details={"ref": f"{parent.type}/{parent.id}"})
        return str((self._vault / node.path).parent.relative_to(self._vault))

    def build_args(
        self, schema: EntityType, *, id_: str, title: str | None, parent: EntityURI | None, fields: Mapping[str, object] | None = None
    ) -> dict[str, object]:
        needed = set(schema.placement.for_parent(has_parent=parent is not None).placeholders)
        parent_path = self.parent_path_of(parent) if PARENT_PATH in needed else None
        return self.fill_args(schema, id_=id_, title=title, parent_path=parent_path, fields=fields)

    @staticmethod
    def fill_args(
        schema: EntityType, *, id_: str, title: str | None, parent_path: str | None, fields: Mapping[str, object] | None = None
    ) -> dict[str, object]:
        needed = set(schema.placement.for_parent(has_parent=parent_path is not None).placeholders)
        args: dict[str, object] = {"id": id_}
        if "id" in needed:
            args["slug"] = word_slugify(title) if title else id_
        else:
            args["slug"] = id_
        if parent_path is not None:
            args[PARENT_PATH] = parent_path
        if {"yyyy", "mm"} & needed:
            match = _DATE_ID_RE.match(id_)
            month = (match.group(1), match.group(2)) if match else dated_folder(schema, fields or {})
            if month is not None:
                args.setdefault("yyyy", month[0])
                args.setdefault("mm", month[1])
        return args

    def id_on_disk(self, schema: EntityType, args: dict[str, object]) -> bool:
        placement = schema.placement.for_parent(has_parent=PARENT_PATH in args)
        if "id" not in placement.placeholders or "slug" not in placement.placeholders:
            return False
        try:
            rel = placement.path_for({**args, "slug": "__ANY__"})
        except PatternError:
            return False
        return any(self._vault.glob(rel.replace("__ANY__", "*")))

    def mint_id(self, type_: str) -> str:
        top = self._retired().get(type_, 0)
        return str(max(self._graph.max_numeric_id(type_), top if isinstance(top, int) else 0) + 1)

    def mint_handle(self, parent: EntityURI) -> int:
        return self._graph.max_handle(str(parent)) + 1

    def retired(self, type_: str, id_: str) -> bool:
        held = self._retired().get(type_)
        return isinstance(held, list) and id_ in held

    def free_slug(self, type_: str, slug: str) -> str:
        n, out = 1, slug
        while self.retired(type_, out):
            n += 1
            out = f"{slug}-{n}"
        return out

    def mint_slug(self, type_: str, title: str) -> str:
        slug = word_slugify(title)

        def taken(candidate: str) -> bool:
            return self.retired(type_, candidate) or self._graph.get_node(str(EntityURI(type=type_, id=candidate))) is not None

        out = self.free_slug(type_, slug)
        if not taken(out):
            return out
        n = 2
        while taken(out := f"{slug}-{n}"):
            n += 1
        return out

    def retire(self, type_: str, id_: str, *, numeric: bool) -> str | None:
        retired = self._retired()
        if not retire_id(retired, type_, id_, numeric=numeric):
            return None
        write_retired(self._vault, retired)
        return RETIRED_IDS

    def _retired(self) -> dict[str, int | list[str]]:
        return read_retired(self._vault)

    @staticmethod
    def relocate(schema: EntityType, old_path: Path, new_path: Path) -> None:
        src, dst = (old_path.parent, new_path.parent) if schema.placement.is_container else (old_path, new_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            src.replace(dst)
        except OSError:
            import shutil  # noqa: PLC0415

            if src.is_dir():
                shutil.copytree(src, dst)
                shutil.rmtree(src)
            else:
                shutil.copy2(src, dst)
                src.unlink()


def read_retired(vault: Path) -> dict[str, int | list[str]]:
    try:
        raw: dict[str, int | list[str]] = json.loads((vault / RETIRED_IDS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return raw


def retire_id(retired: dict[str, int | list[str]], type_: str, id_: str, *, numeric: bool) -> bool:
    held = retired.get(type_)
    if numeric:
        if not id_.isdigit() or (isinstance(held, int) and int(id_) <= held):
            return False
        retired[type_] = int(id_)
        return True
    slugs = held if isinstance(held, list) else []
    if id_ in slugs:
        return False
    retired[type_] = sorted([*slugs, id_])
    return True


def union_retired(*versions: bytes | None) -> bytes:
    merged: dict[str, int | list[str]] = {}
    kinds: dict[str, bool] = {}
    for data in versions:
        for raw in _readings(data):
            for type_, held in raw.items():
                numeric = isinstance(held, int)
                if kinds.setdefault(type_, numeric) is not numeric:
                    msg = f"retired ids of {type_} are numbers on one side and names on the other"
                    raise ValueError(msg)
                for id_ in [str(held)] if isinstance(held, int) else held:
                    _ = retire_id(merged, type_, id_, numeric=numeric)
    return (json.dumps(dict(sorted(merged.items())), indent=2) + "\n").encode("utf-8")


def _readings(data: bytes | None) -> list[dict[str, int | list[str]]]:
    if data is None:
        return []
    halves = [_half(data, keep_first=True), _half(data, keep_first=False)]
    try:
        return [json.loads(half) for half in dict.fromkeys(halves)]
    except ValueError as exc:
        msg = f"{RETIRED_IDS} cannot be read, not even side by side; repair it by hand"
        raise ValueError(msg) from exc


def _half(data: bytes, *, keep_first: bool) -> bytes:
    kept: list[bytes] = []
    section = ""
    for line in data.splitlines(keepends=True):
        if line.startswith(b"<<<<<<<"):
            section = "first"
        elif section and line.startswith(b"|||||||"):
            section = "base"
        elif section and line.startswith(b"======="):
            section = "second"
        elif section and line.startswith(b">>>>>>>"):
            section = ""
        elif section in {"", "first" if keep_first else "second"}:
            kept.append(line)
    return b"".join(kept)


def retired_numbers(data: bytes | None) -> set[str]:
    return {
        f"{type_}/{number}"
        for raw in _readings(data)
        for type_, held in raw.items()
        if isinstance(held, int)
        for number in range(1, held + 1)
    }


def write_retired(vault: Path, retired: dict[str, int | list[str]]) -> None:
    path = vault / RETIRED_IDS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(sorted(retired.items())), indent=2) + "\n", encoding="utf-8")


def declared_path(schemas: dict[str, EntityType], type_: str, *, id_: str) -> str | None:
    schema = schemas.get(type_)
    if schema is None:
        return None
    try:
        return schema.placement.path_for({"id": id_, "slug": id_})
    except PatternError:
        return None


def profile_kernel_path(schemas: dict[str, EntityType]) -> str:
    placed = declared_path(schemas, "profile", id_="me")
    if placed is None:
        require_type(schemas, "profile")
        msg = "profile_kernel_unplaceable: the profile kind's file_pattern cannot place id 'me'"
        raise InternalError(msg)
    return placed


def resolve_entity_path(vault: Path, schemas: dict[str, EntityType], graph: GraphReads, type_: str, id_: str) -> Path:
    schema = require_type(schemas, type_)
    node = graph.get_node(str(EntityURI(type=type_, id=id_)))
    if node is not None and node.path is not None:
        path = vault / node.path
        if path.exists():
            return path
    if not schema.placement.needs_parent:
        candidate = _guessed_path(vault, schema, id_)
        if candidate is not None and candidate.exists():
            return candidate
    msg = f"not_found: {type_}/{id_}"
    raise NotFoundError(msg, details={"ref": f"{type_}/{id_}"})


def _guessed_path(vault: Path, schema: EntityType, id_: str) -> Path | None:
    args: dict[str, object] = {"id": id_, "slug": id_}
    if {"yyyy", "mm"} <= set(schema.placement.placeholders) and not _DATE_ID_RE.match(id_):
        try:
            pattern = schema.placement.path_for({**args, "yyyy": "__YYYY__", "mm": "__MM__"})
        except PatternError:
            return None
        found = sorted(vault.glob(pattern.replace("__YYYY__", "[0-9][0-9][0-9][0-9]").replace("__MM__", "[0-9][0-9]")))
        return found[0] if found else None
    try:
        return vault / schema.placement.path_for(args)
    except PatternError:
        return None


def read_entity_markdown(vault: Path, schemas: dict[str, EntityType], graph: GraphReads, type_: str, id_: str) -> str:
    return resolve_entity_path(vault, schemas, graph, type_, id_).read_text(encoding="utf-8")


__all__ = [
    "EntityPlacement",
    "declared_path",
    "profile_kernel_path",
    "read_entity_markdown",
    "read_retired",
    "resolve_entity_path",
    "retire_id",
    "write_retired",
]

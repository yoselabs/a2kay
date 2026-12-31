from __future__ import annotations

from dataclasses import dataclass
from itertools import starmap
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.history.sync import snapshots
from a2kay.services.history.sync.notices import Notice

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


@dataclass(frozen=True)
class Aligned:
    files: tuple[dict[str, bytes], ...]
    sources: tuple[dict[str, str], ...]
    notices: tuple[Notice, ...]


def identities(files: Mapping[str, bytes], schemas: Mapping[str, EntityType]) -> dict[str, str]:
    found: dict[str, str] = {}
    for path, data in files.items():
        held = snapshots.identity(path, data, schemas)
        if held is None:
            continue
        key = held.uri.anchor
        if key in found:
            msg = f"duplicate identity {key}: {found[key]}, {path}"
            raise ValueError(msg)
        found[key] = path
    return found


def align(
    base: Mapping[str, bytes],
    published: Mapping[str, bytes],
    late: Mapping[str, bytes],
    schemas: Mapping[str, EntityType],
) -> Aligned:
    states = (base, published, late)
    before, sent, unsent = indexes = tuple(identities(state, schemas) for state in states)
    moves: list[list[tuple[str, str]]] = [[], [], []]
    notices: list[Notice] = []
    for key, old in before.items():
        sent_path, late_path = sent.get(key), unsent.get(key)
        target = sent_path if sent_path is not None and sent_path != old else late_path or sent_path or old
        if sent_path and late_path and old != sent_path != late_path != old:
            notices.append(
                Notice(
                    path=target,
                    reason=f"published placement stands; late placement was {late_path}",
                    side="late",
                    content=late[late_path],
                    field="path",
                )
            )
        for index, paths in enumerate(indexes):
            source = paths.get(key)
            if source is None or source == target:
                continue
            kind = key.split("/", 1)[0]
            if schemas[kind].placement.is_container:
                moves[index].append((str(PurePosixPath(source).parent), str(PurePosixPath(target).parent)))
            else:
                moves[index].extend(
                    ((source, target), (attachments_dir(Path(source)).as_posix(), attachments_dir(Path(target)).as_posix()))
                )
    sources = tuple(starmap(_sources, zip(states, moves, strict=True)))
    return Aligned(
        tuple({new: state[old] for new, old in source.items()} for state, source in zip(states, sources, strict=True)),
        sources,
        tuple(notices),
    )


def _sources(files: Mapping[str, bytes], moves: list[tuple[str, str]]) -> dict[str, str]:
    result: dict[str, str] = {}
    ordered = sorted(moves, key=lambda move: len(move[0]), reverse=True)
    for path in files:
        destination = path
        for old, new in ordered:
            if path == old or path.startswith(old + "/"):
                destination = new + path[len(old) :]
                break
        if destination in result:
            msg = f"record move would overwrite {destination}"
            raise ValueError(msg)
        result[destination] = path
    return result

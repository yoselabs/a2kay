"""The stage step of ``a2kay migrate`` (ADR 0083, vault format 11).

``stage`` is a kind now and ``project.stages`` (a list of names) is gone. For each project holding the list, each name
becomes a stage entity under it, in the list's order (its handle is the order), the pages that said ``stage: <name>`` link the
entity, and the list is dropped from the project. A page belongs to the project it sits under, or names it in
``projects``. Only the lines a step names are edited.

What the step cannot decide it asks (ADR 0084, ``questions.py``) and leaves as it is until answered: a list kept in
alphabetical order may have lost its order (``stage-order``), a stage name of a page that no stage of its project has
(``stage-name``: create it, map it to a stage, or drop the link) and a stage that carries no dates (``stage-dates``). The step
reads the stage entities on disk, so a rerun with answers finishes what the first run left; it asks only while the vault is
before format 11, so a finished migration never asks again.
"""

from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.vault.slug import word_slugify
from a2kay_migrations.kind_rename import listed, notes, read
from a2kay_migrations.questions import Question

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay_migrations.questions import Inquiry

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE = re.compile(r"^type:[ \t]*['\"]?(\w+)['\"]?[ \t]*$", re.MULTILINE)
_STAGES = re.compile(r"^stages:[^\n]*\n?(?:(?:[ \t]+[^\n]*|-[^\n]*)\n?)*", re.MULTILINE)
_STAGE_LINE = re.compile(r"^(stage:[ \t]*)(.*?)[ \t]*$", re.MULTILINE)
_STAGE_FILE = re.compile(r"(\d+)-[^/]*\.md$")
_YAML = YAML(typ="safe")
_RANGE = re.compile(r"^(\d{4}-\d{2}-\d{2})?\.\.(\d{4}-\d{2}-\d{2})?$")
_DATES_FORMAT = "YYYY-MM-DD..YYYY-MM-DD (either side may be left blank), or `unknown`"


def _front(text: str | None) -> re.Match[str] | None:
    return _FRONT.match(text) if text is not None else None


def _kind(front: re.Match[str]) -> str:
    found = _TYPE.search(front.group(2))
    return found.group(1) if found else ""


def _names(front: str) -> list[str]:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return []
    stages = loaded.get("stages") if isinstance(loaded, dict) else None
    items: list[object] = list(stages) if isinstance(stages, list) else []
    names = [text for n in items if (text := str(n).strip())]
    return list(dict.fromkeys(names))


def _highest_stage(root: Path) -> int:
    found = (_STAGE_FILE.search(p.name) for p in (root).glob("Projects/*/stages/*.md"))
    return max((int(m.group(1)) for m in found if m), default=0)


def _handle(file: Path) -> int:
    found = re.search(r"^handle:[ \t]*(\d+)", read(file) or "", re.MULTILINE)
    return int(found.group(1)) if found else 0


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"" else value


def migrate_stages(layout: VaultLayout, say: Callable[[str], None], inquiry: Inquiry) -> None:
    """Make stage entities from each project's ``stages`` list, link the pages that name one, and ask what it cannot decide."""
    if not inquiry.active:
        return
    root = layout.vault_root
    next_id = _highest_stage(root) + 1
    for readme in sorted(root.glob("Projects/*/README.md")):
        text = read(readme)
        front = _front(text)
        if text is None or front is None or _kind(front) != "project" or not (names := _names(front.group(2))):
            continue
        slug = readme.parent.name
        order = _order(slug, names, inquiry)
        if order is None:
            continue
        held = max((_handle(f) for f in (readme.parent / "stages").glob("*.md")), default=0)
        for handle, name in enumerate(order, start=held + 1):
            _make_stage(root, slug, next_id, name, handle)
            next_id += 1
        head = _STAGES.sub("", front.group(2), count=1).rstrip("\n")
        atomic_write_text(readme, front.group(1) + head + text[front.end(2) :])
        say(
            f"{slug}: {len(order)} stage(s) made from its stages list, in the list's order "
            "(check it: a list kept alphabetically lost its order)"
            if order == names
            else f"{slug}: {len(order)} stage(s) made from its stages list, in the order the owner gave"
        )
    stages = _stages_on_disk(root)
    _link_pages(root, stages, say, inquiry)
    _ask_dates(root, stages, say, inquiry)


def _order(slug: str, names: list[str], inquiry: Inquiry) -> list[str] | None:
    """The order to make the stages in: the list's own unless it is alphabetical (a list that was sorted lost its order), then asked."""
    if len(names) < 2 or names != sorted(names, key=str.casefold):
        return names
    question = Question(
        f"stage-order:{slug}",
        f"project/{slug}",
        f"the stages list is in alphabetical order, so it may have lost the real order: {', '.join(names)}. "
        "Answer `keep` if this is the order, or the same names in order",
        ("keep",),
        "a list of exactly these names, in order",
    )
    answer = inquiry.ask(question, lambda a: isinstance(a, list) and sorted(map(str, a)) == sorted(names))
    if answer is None:
        return None
    return names if answer == "keep" or not isinstance(answer, list) else [str(a) for a in cast("list[object]", answer)]


def _make_stage(root: Path, slug: str, stage_id: int, name: str, handle: int) -> None:
    file = root / "Projects" / slug / "stages" / f"{stage_id:04d}-{word_slugify(name)}.md"
    file.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(file, f"---\ntype: stage\ntitle: {_quote(name)}\nhandle: {handle}\n---\n")


def _stages_on_disk(root: Path) -> dict[str, dict[str, tuple[int, str, Path]]]:
    """Each project's stages by title: ``{slug: {title: (id, title, file)}}``."""
    found: dict[str, dict[str, tuple[int, str, Path]]] = {}
    for file in sorted(root.glob("Projects/*/stages/*.md")):
        front = _front(read(file))
        number = _STAGE_FILE.search(file.name)
        loaded = _load(front.group(2)) if front else _load("")
        if number is None or not isinstance(loaded.get("title"), str):
            continue
        found.setdefault(file.parent.parent.name, {})[loaded["title"]] = (int(number.group(1)), loaded["title"], file)
    return found


def _load(front: str) -> dict[str, object]:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _quote(name: str) -> str:
    return "'" + name.replace("'", "''") + "'" if re.search(r"[:#\[\]{}&*!|>'\"%@`,]|^[-?\s]|\s$", name) else name


def _link(stage_id: int, title: str) -> str:
    return f"'[[stage/{stage_id}|{title.replace(chr(39), chr(39) * 2)}]]'"


def _set_stage_line(path: Path, text: str, front: re.Match[str], line: re.Match[str], value: str | None) -> None:
    """Write the page with its ``stage:`` line holding ``value``, or without the line when ``value`` is ``None``."""
    if value is None:
        after = front.group(2)[line.end() :]
        head = front.group(2)[: line.start()] + after.removeprefix("\n") if after else front.group(2)[: line.start()].removesuffix("\n")
    else:
        head = front.group(2)[: line.start()] + line.group(1) + value + front.group(2)[line.end() :]
    atomic_write_text(path, front.group(1) + head + text[front.end(2) :])


def _link_pages(
    root: Path,
    stages: dict[str, dict[str, tuple[int, str, Path]]],
    say: Callable[[str], None],
    inquiry: Inquiry,
) -> None:
    unmatched: dict[tuple[str, str], list[Path]] = {}
    linked: list[Path] = []
    for path in notes(root):
        text = read(path)
        front = _front(text)
        if text is None or front is None or (line := _STAGE_LINE.search(front.group(2))) is None:
            continue
        value = _unquote(line.group(2))
        if value.startswith("[[") or not value:
            continue
        rel = path.relative_to(root)
        homes = [s for s in stages if rel.parts[:2] == ("Projects", s) or f"project/{s}" in front.group(2)]
        if not homes:
            say(f"{rel}: stage {value!r} belongs to no project that has stages")
            continue
        hit = next((stages[s][value] for s in homes if value in stages[s]), None)
        if hit is None:
            unmatched.setdefault((homes[0], value), []).append(path)
            continue
        _set_stage_line(path, text, front, line, _link(hit[0], hit[1]))
        linked.append(path)
    if linked:
        say(f"linked {len(linked)} page(s) to their stage: {listed(root, linked)}")
    for (slug, value), paths in unmatched.items():
        if (done := _resolve_name(root, (slug, value), paths, stages, inquiry)) is not None:
            say(done)


def _resolve_name(
    root: Path,
    key: tuple[str, str],
    paths: list[Path],
    stages: dict[str, dict[str, tuple[int, str, Path]]],
    inquiry: Inquiry,
) -> str | None:
    """Ask what to do with a stage name no stage has, apply the answer to ``paths``, and return the sentence saying so."""
    slug, value = key
    titles = list(stages[slug])
    shown = ", ".join(str(p.relative_to(root)) for p in paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")
    question = Question(
        f"stage-name:{slug}:{value}",
        f"project/{slug}",
        f"{len(paths)} page(s) say stage {value!r}, which no stage of {slug} has ({shown}). Stages: {', '.join(titles)}",
        ("create", "drop", *(f"map:{t}" for t in titles)),
    )
    answer = inquiry.ask(question)
    if answer is None:
        return None
    if answer == "create":
        handle = max((_handle(f) for _, _, f in stages[slug].values()), default=0) + 1
        stage_id = max(i for ids in stages.values() for i, _, _ in ids.values()) + 1
        _make_stage(root, slug, stage_id, value, handle)
        target: tuple[int, str] | None = (stage_id, value)
        stages[slug][value] = (stage_id, value, root / "Projects" / slug / "stages" / f"{stage_id:04d}-{word_slugify(value)}.md")
    elif answer == "drop":
        target = None
    else:
        target = stages[slug][str(answer).removeprefix("map:")][:2]
    for path in paths:
        text = read(path)
        front = _front(text)
        if text is None or front is None or (line := _STAGE_LINE.search(front.group(2))) is None:
            continue
        _set_stage_line(path, text, front, line, None if target is None else _link(*target))
    return f"{slug}: stage {value!r} of {len(paths)} page(s) answered as {answer}"


def _ask_dates(root: Path, stages: dict[str, dict[str, tuple[int, str, Path]]], say: Callable[[str], None], inquiry: Inquiry) -> None:
    dated: list[Path] = []
    for slug, by_title in stages.items():
        for stage_id, title, file in by_title.values():
            text = read(file)
            front = _front(text)
            if text is None or front is None:
                continue
            held = _load(front.group(2))
            if held.get("starts_on") or held.get("ends_on"):
                continue
            question = Question(
                f"stage-dates:stage/{stage_id}",
                f"stage/{stage_id}",
                f"stage {title!r} of project {slug} has no dates, which the migration cannot know",
                ("unknown",),
                _DATES_FORMAT,
            )
            answer = inquiry.ask(question, _valid_range)
            if answer in (None, "unknown"):
                continue
            starts, ends = _RANGE.match(str(answer)).groups()  # type: ignore[union-attr]  # _valid_range matched it
            lines = (f"starts_on: {starts}\n" if starts else "") + (f"ends_on: {ends}\n" if ends else "")
            atomic_write_text(file, front.group(1) + front.group(2) + "\n" + lines.rstrip("\n") + text[front.end(2) :])
            dated.append(file)
    if dated:
        say(f"gave dates to {len(dated)} stage(s): {listed(root, dated)}")


def _valid_range(answer: object) -> bool:
    found = _RANGE.match(str(answer))
    if found is None or not any(found.groups()):
        return False
    try:
        start, end = (date.fromisoformat(g) if g else None for g in found.groups())
    except ValueError:
        return False
    return start is None or end is None or start <= end

"""A conversation's Action items brought into the grammar (ADR 0075, vault format 8): a step of ``a2kay migrate``.

From format 8 a write whose Action items section holds a line outside ``- [ ] (owner) text`` is refused
(:mod:`a2kay.core.calls.action_items`). The minutes written before the rule follow no rule at all, so this step
rewrites each of their sections, and **no item is dropped**: a plain bullet, a star, a numbered line, a box with
no owner and a line of prose all become an item. Where the step had to guess it says so, line by line, for the
owner to look at:

- ``owner not named``: the line named nobody, so the owner is ``others``;
- ``owner taken from the sentence``: ``Ana Ortiz: send it`` became ``(others — Ana Ortiz)``; the step cannot know
  that a name is the vault's own owner (who is ``me``), so every such line is flagged;
- ``was prose``: a line that was no bullet at all;
- ``date was not a date``: ``📅 tomorrow`` lost its emoji and kept its words.

An explicit ``None.`` / ``- None`` becomes ``_(none)_``. A heading that is not exactly ``Action items`` (a
``Action items — none formally agreed``) is another section and is not touched. The edit is on the section's lines
only, so nothing else in a hand-written note moves; a second run changes nothing and says nothing.
"""

from __future__ import annotations

import io
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final, NamedTuple

from ruamel.yaml import YAML

from a2kay.core.calls.action_items import parse_section
from a2kay_migrations.owner_names import Owner, Person, load_owner

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_CONVERSATION = re.compile(r"^type:[ \t]*['\"]?conversation['\"]?[ \t]*$", re.MULTILINE)
_HEADING = re.compile(r"^\s{0,3}(?P<hashes>#{1,6})\s+(?P<title>.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_LEAD = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_BOX = re.compile(r"^\[(?P<mark>[ xX]?)\]\s*")
_OWNER = re.compile(r"^\((?P<owner>(?:[^()]|\([^()]*\))+)\)\s*")
_NAME = r"[A-Z][\w'\u2019.-]*(?: [A-Z][\w'\u2019.-]*){0,2}"
_LABEL = re.compile(r"^(?P<label>[^:]{1,80}?):\s+(?P<text>\S.*)$")
_LABEL_NAME = re.compile(rf"^{_NAME}$")
_LABEL_SPLIT = re.compile(r"\s*(?:/|,|&|\band\b)\s*")
_LABEL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}\b.*$")
_MORE_LABELS = re.compile(rf"(?<=[.;])\s+(?={_NAME}:\s)")
#: Words before a colon that are a heading of the sentence, not a person.
_NOT_PEOPLE = frozenset(
    {
        "open",
        "everyone",
        "all",
        "anyone",
        "both",
        "team",
        "note",
        "notes",
        "todo",
        "tbd",
        "question",
        "none",
        "others",
        "target",
        "status",
        "context",
        "goal",
        "deadline",
        "next",
        "source",
        "summary",
    }
)
#: A ``Word:`` that heads a note (``Target: ready by Friday``), so the line is no item at all.
_NOT_ITEMS = frozenset({"target", "status", "context", "goal", "deadline", "next", "source", "summary"})
_SPEAKER = re.compile(rf"^\s*(?:\*\*(?P<bold>{_NAME}):?\*\*:?|(?P<plain>{_NAME}):)\s*$")
_KEY_LINE = re.compile(r"^\s*(?:[a-z]+_[a-z_]+\b|(?:-{3,}|\*{3,})\s*$|>|\||<!--)")
_DATE = re.compile(r"\s*📅\s*(?P<date>\d{4}-\d{2}-\d{2})\s*$")
_STRAY_DATE = re.compile(r"\s*📅\s*(?P<words>.*)$")
_NONE = re.compile(r"^\s*(?:[-*+]\s+)?(?:_\(none\)_|\(none\)|none\.?)\s*$", re.IGNORECASE)
NONE_LINE: Final = "_(none)_"
#: How many flagged lines the run names before it only counts the rest.
_NAMED_LINES = 300
_NOBODY = Owner()
_ASK_YAML = YAML(typ="safe")
_ASK_YAML.default_flow_style = False
_ASK_YAML.indent(mapping=2, sequence=4, offset=2)  # the way the vault's own writer lays a list out
_ASK_YAML.allow_unicode = True


@dataclass
class Scene:
    """One conversation as the step reads it: who was in it, what was decided on the way, what must be asked."""

    members: tuple[Person, ...] = ()
    tiers: Counter[str] = field(default_factory=Counter)
    asks: list[tuple[str, str, tuple[Person, ...]]] = field(default_factory=list)  # (the line, the bare name, who it fits)
    line: str = ""
    decided: list[str] = field(default_factory=list)  # each bare name settled on the line being read, with its tier
    detail: list[str] = field(default_factory=list)  # what the owner needs to judge the line being read


def normalise_line(line: str, owner: Owner = _NOBODY, label: str | None = None, scene: Scene | None = None) -> tuple[str, str | None]:
    """The line in the grammar (two or more lines when it held two ``Name:`` parts), and what the step had to guess.

    ``owner`` says who ``me`` is; ``label`` is the speaker label above the line (``**Quinn:**``), the owner of an unowned item;
    ``scene`` holds the conversation's participants, which settle a bare first name.
    """
    if scene is not None:
        scene.line = line.strip()
    if not line.strip():
        return line, None
    if _NONE.match(line):
        return NONE_LINE, None
    if len(parse_section(line).items) == 1:
        return line, None
    was_prose = _LEAD.match(line) is None and _BOX.match(line.strip()) is None
    rest = _LEAD.sub("", line, count=1).strip()
    box = _BOX.match(rest)
    done = box is not None and box["mark"] in "xX" and box["mark"] != ""
    if box is not None:
        rest = rest[box.end() :]
    mark = "x" if done else " "
    parts = _split_labels(rest) if _OWNER.match(rest) is None else None
    if parts is not None:
        made = [normalise_line(f"- [{mark}] {part}", owner, label, scene) for part in parts]
        flags = [f for _, f in made if f]
        return "\n".join(text for text, _ in made), "; ".join([f"split into {len(parts)} items", *flags])
    owner_text, rest, flags = _owner(rest, owner, label, scene)
    due = ""
    dated = _DATE.search(rest)
    if dated is not None:
        due, rest = f" 📅 {dated['date']}", rest[: dated.start()].rstrip()
    else:
        stray = _STRAY_DATE.search(rest)
        if stray is not None:
            words = stray["words"].strip()
            rest = rest[: stray.start()].rstrip() + (f" (due: {words})" if words else "")
            flags.append("date was not a date")
    if was_prose:
        flags = ["was prose"]
    if not rest.strip():
        rest = "(no text)"
        flags.append("no text")
    return f"- [{mark}] ({owner_text}) {rest.strip()}{due}", ", ".join(flags) or None


def _label_names(label: str) -> list[str] | None:
    """The people a ``Name / Name, 2026-10-19: …`` label names; ``[]`` for a word that is no person; ``None`` for no label."""
    if label.strip().casefold() in _NOT_PEOPLE:
        return []
    names = [str(p) for p in _LABEL_SPLIT.split(label.strip()) if p and not _LABEL_DATE.match(p)]
    if not names or not all(_LABEL_NAME.match(n) and n.casefold() not in _NOT_PEOPLE for n in names):
        return None
    return names


def _split_labels(rest: str) -> list[str] | None:
    """The segments of a line that holds two or more ``Name: …`` parts, else ``None``."""
    pieces = _MORE_LABELS.split(rest)
    if len(pieces) < 2:
        return None
    for piece in pieces:
        found = _LABEL.match(piece)
        if found is None or not _label_names(found["label"]):
            return None
    return pieces


def _owner(rest: str, owner: Owner, label: str | None, scene: Scene | None) -> tuple[str, str, list[str]]:
    """The owner of a line's remaining text, the text after it, and the guesses made."""
    explicit = _OWNER.match(rest)
    if explicit is not None:
        return explicit["owner"].strip(), rest[explicit.end() :], []
    found = _LABEL.match(rest)
    names = _label_names(found["label"]) if found is not None else None
    if found is not None and names:
        extra = ", ".join(p.strip() for p in _LABEL_SPLIT.split(found["label"]) if _LABEL_DATE.match(p.strip()))
        text = found["text"] + (f" ({extra})" if extra else "")
        who, flags = _owners(names, owner, scene)
        return who, text, flags
    if label is not None:
        who, flags = _owners([label], owner, scene)
        return who, rest, ["owner from the speaker label above", *flags]
    return "others", rest, ["owner not named"]


def _owners(names: list[str], owner: Owner, scene: Scene | None) -> tuple[str, list[str]]:
    """The owner text for the people a label names, and the guesses made (a bare first name is settled by the participants)."""
    mine: list[str] = []
    others: list[str] = []
    flags: list[str] = []
    unsettled = False  # a name only the sentence gave
    for name in names:
        found = owner.resolve(name, scene.members) if scene is not None else None
        if found is not None and found.tier != "none":
            scene.tiers[found.tier] += 1  # type: ignore[union-attr]  # a result implies a scene
            scene.decided.append(f"{name} {found.tier}")  # type: ignore[union-attr]
            if found.tier in {"high", "low"}:
                mine.append(name)
                if found.tier == "low":
                    flags.append("assumed: not a participant")
                    scene.detail.append("participants: " + (", ".join(m.title for m in scene.members) or "none recorded"))  # type: ignore[union-attr]
            elif found.tier == "medium":
                others.append(found.who)
                if owner.judge(name) != "other":  # the name could also be the owner's: a unique other first name is silent
                    flags.append("could be the owner assigned in absence")
            else:
                others.append(f"{name}, unresolved")
                flags.append("unresolved: asked the owner")
                scene.detail.append("candidates: " + ", ".join(c.title for c in found.candidates))  # type: ignore[union-attr]
                scene.asks.append((scene.line, name, found.candidates))  # type: ignore[union-attr]
            continue
        verdict = owner.judge(name)
        unsettled = unsettled or verdict != "me"
        (mine if verdict == "me" else others).append(name)
        if verdict == "unsure":
            flags.append("name could be the owner or another person")
    flags = list(dict.fromkeys(flags))
    if mine:
        return "me" + "".join(f" + {o}" for o in others), flags
    return "others — " + " + ".join(others), flags or (["owner taken from the sentence"] if unsettled else [])


def migrate_action_items(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Rewrite the Action items section of every conversation in the vault, saying what was changed and what was guessed."""
    owner = load_owner(layout)
    notes = 0
    lines = 0
    asked = 0
    everything = os.environ.get("A2KAY_MIGRATE_LEDGER") == "all"
    every: list[str] = []
    tiers: Counter[str] = Counter()
    flagged: list[str] = []
    for path in _conversation_files(layout.vault_root):
        text = path.read_text(encoding="utf-8")
        front = _FRONT.match(text)
        scene = Scene(owner.roster(front["front"]) if front is not None else ())
        changed, rewrites = _rewrite(text, owner, scene)
        tiers.update(scene.tiers)
        if not rewrites:
            continue
        path.write_text(changed, encoding="utf-8")
        asked += _file_asks(layout.vault_root, path.stem, scene.asks)
        notes += 1
        lines += len(rewrites)
        ref = f"conversation/{path.stem}"
        flagged.extend(f"{ref}: {r.flag}: `{r.old.strip()}`{r.outcome}" for r in rewrites if r.flag is not None)
        if everything:
            every.extend(f"{ref}: {r.decided}: `{r.old.strip()}`{r.outcome}" for r in rewrites if r.decided)
    if not notes:
        return
    if not owner.names:
        say("the owner's names are not known (no title or aliases in Profile/me.md, A2KAY_MIGRATE_OWNER_NAMES unset): no line is (me)")
    say(
        f"normalised the Action items of {notes} conversation(s) into `- [ ] (owner) text`: {lines} line(s) rewritten, "
        f"{len(flagged)} flagged for the owner to look at (none was dropped)"
    )
    if tiers:
        say(
            "a bare first name settled by who took part: "
            + ", ".join(f"{tiers[t]} {t}" for t in ("high", "medium", "low", "unresolved"))
            + f"; {asked} ask(s) filed for the unresolved"
        )
    for sentence in every:
        say(sentence)
    for sentence in flagged[:_NAMED_LINES]:
        say(sentence)
    if len(flagged) > _NAMED_LINES:
        say(f"... and {len(flagged) - _NAMED_LINES} more flagged line(s)")


def _file_asks(vault_root: Path, conversation: str, asks: list[tuple[str, str, tuple[Person, ...]]]) -> int:
    """File one ask per bare name that fits more than one participant: who owns the line, with the candidates as options."""
    folder = vault_root / "Asks"
    taken: list[int] = []
    for existing in folder.glob("*.md") if folder.is_dir() else []:
        found = re.match(r"(\d+)-", existing.name)
        if found is not None:
            taken.append(int(found[1]))
    number = max(taken, default=0)
    for line, name, candidates in asks:
        number += 1
        titles = [c.title for c in candidates]
        front = {
            "title": f"Which {name} owns this action item?",
            "about": [f"[[conversation/{conversation}]]", *(f"[[person/{c.id}]]" for c in candidates if c.id)],
            "options": titles,
            "asked_by": "migrate",
            "payload": {"conversation": conversation, "line": line, "name": name},
            "type": "ask",
        }
        out = io.StringIO()
        _ASK_YAML.dump(front, out)
        slug = re.sub(r"[^a-z0-9]+", "-", f"which {name} owns {conversation}".casefold()).strip("-")
        folder.mkdir(exist_ok=True)
        (folder / f"{number:03d}-{slug}.md").write_text(
            f"---\n{out.getvalue()}---\nThe line `{line}` names {name}, and more than one participant of this conversation fits "
            f"({', '.join(titles)}). Answer with the person who owns it; the line stays `({name}, unresolved)` until then.\n",
            encoding="utf-8",
        )
    return len(asks)


def _conversation_files(vault_root: Path) -> list[Path]:
    out: list[Path] = []
    for path in sorted(vault_root.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(vault_root).parts):
            continue
        try:
            head = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        front = _FRONT.match(head)
        if front is not None and _CONVERSATION.search(front["front"]):
            out.append(path)
    return out


def _rewrite(text: str, owner: Owner, scene: Scene) -> tuple[str, list[Rewrite]]:
    """``text`` with the Action items section normalised, and each line that changed (the old line, its flag).

    A line that is no item at all (``**Quinn:**``, ``ended_at estimated: …``) moves to just above the heading, so the
    section holds only items; a speaker label gives its owner to the unowned items under it.
    """
    lines = text.splitlines(keepends=True)
    start = _section_start(lines)
    if start is None:
        return text, []
    level = len(_HEADING.match(lines[start])["hashes"])  # type: ignore[index]  # _section_start matched this line
    rewrites: list[Rewrite] = []
    moved: list[str] = []
    kept: list[str] = []
    fenced = False
    label: str | None = None
    for i in range(start + 1, len(lines)):
        raw = lines[i]
        body = raw.rstrip("\r\n")
        ending = raw[len(body) :]
        if _FENCE.match(body):
            fenced = not fenced
            kept.append(raw)
            continue
        heading = _HEADING.match(body)
        if not fenced and heading is not None and len(heading["hashes"]) <= level:
            kept.extend(lines[i:])
            break
        if fenced or heading is not None:
            kept.append(raw)
            continue
        speaker = _SPEAKER.match(body)
        if speaker is not None:
            label = speaker["bold"] or speaker["plain"]
        if speaker is not None or (_LEAD.match(body) is None and _KEY_LINE.match(body)) or _is_note(body):
            moved.append(raw if raw.endswith("\n") else raw + "\n")
            rewrites.append(Rewrite(body, "moved above the section: not an item"))
            continue
        scene.detail.clear()
        scene.decided.clear()
        new, flag = normalise_line(body, owner, label, scene)
        if new != body:
            rewrites.append(Rewrite(body, flag, _outcome(new, scene.detail), ", ".join(scene.decided)))
        kept.append(new + ending)
    gap = [*moved, "\n"] if moved else []
    return "".join([*lines[:start], *gap, lines[start], *kept]), rewrites


class Rewrite(NamedTuple):
    """A line that changed: the old line, what was guessed, and what it became (the owners, and what to judge it by)."""

    old: str
    flag: str | None
    outcome: str = ""
    decided: str = ""


def _is_note(body: str) -> bool:
    """A ``Target: …`` line: a note under the heading, not a commitment."""
    found = _LABEL.match(_LEAD.sub("", body, count=1).strip())
    return found is not None and str(found["label"]).strip().casefold() in _NOT_ITEMS


def _outcome(new: str, detail: list[str]) -> str:
    owners = " | ".join(f"({i.owner})" for i in parse_section(new).items)
    return f" -> {owners}" + (f" [{'; '.join(detail)}]" if detail else "")


def _section_start(lines: list[str]) -> int | None:
    fenced = False
    for i, raw in enumerate(lines):
        body = raw.rstrip("\r\n")
        if _FENCE.match(body):
            fenced = not fenced
            continue
        heading = _HEADING.match(body)
        if not fenced and heading is not None and heading["title"].strip().casefold() == "action items":
            return i
    return None

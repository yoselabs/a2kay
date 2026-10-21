"""Measure a filing-eval run from what it left: the vault, `calls.log` and `out.log`.

The numbers are the ones `filing-eval-2.md` counted by hand, counted here by code from files, never
from an agent's own account of itself. Two halves:

- parsers of the two logs the wrapper (or the MCP tap) writes: `parse_calls_log`, `parse_out_log`,
  `classify_error`, `classify_find`, `normalize_verb`, `recoveries`. Pure, tested in the gate;
- `measure_run`, which adds the vault: new and changed entities against the baseline written at
  `prepare`, kinds against the answer key, provenance, duplicates.

`out.log` holds one block per call: `=== rc=<code> args=<arguments>` then the output. `calls.log`
holds one line per call: the arguments, each followed by a NUL byte (so an argument with a newline
in it survives), then a newline.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ruamel.yaml import YAML, YAMLError

if TYPE_CHECKING:
    from pathlib import Path

#: Kinds an agent may file a point as; the ones whose rules ask for a record (derived_from / source_lost / evidence).
FILED_KINDS = ("observation", "decision", "question", "assessment", "option", "doc", "journal", "inbox", "list_item", "experiment")
PROVENANCE_KINDS = ("observation", "decision", "question", "assessment", "option")
_YAML = YAML(typ="safe")
_BLOCK = re.compile(r"^=== rc=(?P<rc>-?\d+) args=", re.MULTILINE)
_WIKILINK = re.compile(r"\[\[(?P<ref>[^\]|]+)(?:\|[^\]]*)?\]\]")
_REFUSAL = re.compile(
    r"^(?P<outer>Input error|Not allowed|Conflict|Not found|Refused)\s*\((?P<code>\w+)\):\s*(?:(?P<inner>\w+):)?", re.MULTILINE
)

_CLI_VERBS = {
    "intro": "intro",
    "meta intro": "intro",
    "find": "find",
    "graph query": "find",
    "search find": "find",
    "search lex": "find",
    "search hybrid": "find",
    "read": "read",
    "entity read": "read",
    "create": "create",
    "entity create": "create",
    "update": "update",
    "entity update": "update",
    "delete": "delete",
    "entity delete": "delete",
    "feedback": "feedback",
    "meta feedback": "feedback",
    "attachment": "attachment",
    "entity attachment": "attachment",
}
_USAGE_CLASSES = (
    ("unrecognized_arguments", re.compile(r"unrecognized arguments")),
    ("invalid_choice", re.compile(r"invalid choice")),
    ("missing_required", re.compile(r"are required|is required")),
    ("bad_json", re.compile(r"JSON|json")),
    ("ignored_explicit_argument", re.compile(r"ignored explicit argument")),
    ("mcp_schema", re.compile(r"validation error|Input validation|is not valid under any of the given schemas")),
)


@dataclass(frozen=True)
class Call:
    """One call: its arguments as the agent typed them, the exit code (1 for an MCP error result) and the output."""

    args: list[str]
    rc: int
    output: str


def parse_calls_log(text: str) -> list[list[str]]:
    """`calls.log` -> the argument list of each call. A line is NUL-terminated arguments, then a newline."""
    return [chunk.split("\0") for chunk in text.split("\0\n") if chunk]


def parse_out_log(text: str) -> list[Call]:
    """`out.log` -> one `Call` per `=== rc=N args=...` block. The args sit on one line (newlines escaped), the output follows."""
    heads = list(_BLOCK.finditer(text))
    calls: list[Call] = []
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        first, _, rest = text[head.end() : end].partition("\n")
        calls.append(Call(args=first.split(" "), rc=int(head.group("rc")), output=rest.rstrip("\n")))
    return calls


def load_calls(out_log: str, calls_log: str) -> list[Call]:
    """The calls of a run: rc and output from `out.log`, exact arguments from `calls.log` when both logs agree on the count."""
    calls = parse_out_log(out_log)
    argv = parse_calls_log(calls_log)
    if len(argv) != len(calls):
        return calls
    return [Call(args=a, rc=c.rc, output=c.output) for a, c in zip(argv, calls, strict=True)]


def normalize_verb(args: list[str]) -> str:
    """The verb a call used, whichever way it was spelled: `intro`, `find`, `read`, `create`, `update`, `delete`, ..., `help`."""
    words = [a for a in args if not a.startswith("--") or a == "--help"]
    if "--help" in args or "-h" in args:
        return "help"
    if not words:
        return "other"
    for width in (2, 1):
        key = " ".join(words[:width])
        if key in _CLI_VERBS:
            return _CLI_VERBS[key]
    return "other"


def classify_find(args: list[str]) -> str:
    """`text` (a search by words), `recents` (newest first, no words) or `listing` (by kind or filter) for a find call."""
    joined = " ".join(args)
    has_text = (
        bool(re.search(r"(?:^|[\s-])text(?:=|\s)\s*\S|\"text\"\s*:\s*\"\S", joined)) or "search lex" in joined or "search hybrid" in joined
    )
    if has_text:
        return "text"
    if re.search(r"order\W{1,4}-(?:when|updated|created)", joined):
        return "recents"
    return "listing"


def _usage_class(out: str) -> str:
    return next((name for name, pattern in _USAGE_CLASSES if pattern.search(out)), "other_usage")


def classify_error(call: Call) -> tuple[str, str] | None:
    """`("usage", class)`, `("refusal", code)` or `("crash", "traceback")` for a failed call; None for a good one."""
    out = call.output
    if "Traceback (most recent call last)" in out:
        return ("crash", "traceback")
    refusal = _REFUSAL.search(out)
    if refusal:
        return ("refusal", refusal.group("inner") or refusal.group("code"))
    if call.rc == 0:
        return None
    if "usage:" in out or "error:" in out or (call.rc == 1 and _USAGE_CLASSES[-1][1].search(out)):
        return ("usage", _usage_class(out))
    return ("refusal", f"rc{call.rc}")


def recoveries(calls: list[Call]) -> tuple[int, int]:
    """(failed calls, failed calls followed by a later success of the same verb): a refusal the agent got past."""
    failed = recovered = 0
    for i, call in enumerate(calls):
        if classify_error(call) is None:
            continue
        failed += 1
        verb = normalize_verb(call.args)
        if any(classify_error(later) is None and normalize_verb(later.args) == verb for later in calls[i + 1 :]):
            recovered += 1
    return failed, recovered


# --- the vault ------------------------------------------------------------------------------------------------------


@dataclass
class Entity:
    path: str
    type: str
    id: str
    title: str
    fm: dict[str, Any]
    body: str

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    def links(self, name: str) -> list[str]:
        return refs_of(self.fm.get(name))


def refs_of(value: Any) -> list[str]:
    """The `type/id` refs a field holds, whether written `[[type/id|label]]`, `type/id` or a list of either."""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        text = str(item)
        found = _WIKILINK.findall(text)
        out.extend(found or [text.strip()])
    return out


def split_frontmatter(text: str) -> tuple[dict[str, Any], str] | None:
    if not text.startswith("---\n"):
        return None
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        head, sep, body = text[4:].partition("\n---")
        if not sep:
            return None
    try:
        fm = _YAML.load(head)
    except YAMLError:
        return None
    return (fm, body.lstrip("\n")) if isinstance(fm, dict) else None


def entity_id(fm: dict[str, Any], stem: str) -> str:
    """The id an entity answers to: its `id` field, else what its file name says.

    Numeric kinds (decision, question, assessment, ...) keep no `id` in the file; the number leads the
    name (`0021-version-one....md` is `decision/21`). A conversation's id is the file stem, date and all
    (`2026-10-09_15-00-00Z`).
    """
    if fm.get("id") not in (None, ""):
        return str(fm["id"])
    number = None if fm.get("type") == "conversation" else re.match(r"(\d+)-(?!\d)", stem)
    return str(int(number.group(1))) if number else stem


def read_entities(vault: Path) -> dict[str, Entity]:
    """Every entity file of the vault by relative path (any markdown file with a `type` in its front matter)."""
    found: dict[str, Entity] = {}
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault).as_posix()
        if rel.startswith((".a2kay/", ".git/")):
            continue
        parsed = split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
        if parsed and "type" in parsed[0]:
            fm, body = parsed
            found[rel] = Entity(rel, str(fm["type"]), entity_id(fm, path.stem), str(fm.get("title", "")), fm, body)
    return found


def hash_tree(vault: Path) -> dict[str, str]:
    """Relative path -> sha256 of every markdown file outside `.a2kay` and `.git` (the baseline written at prepare)."""
    out: dict[str, str] = {}
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault).as_posix()
        if not rel.startswith((".a2kay/", ".git/")):
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def parent_project(entity: Entity) -> str | None:
    """The project (or research) folder an entity sits under, from its path: `Projects/<id>/...`."""
    match = re.match(r"(Projects|Researches)/([^/]+)/", entity.path)
    if not match:
        return None
    return f"{'project' if match.group(1) == 'Projects' else 'research'}/{match.group(2)}"


def norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def has_provenance(entity: Entity) -> bool:
    return any(entity.fm.get(k) for k in ("derived_from", "source_lost", "evidence"))


# --- the answer key -------------------------------------------------------------------------------------------------


@dataclass
class UnitResult:
    unit: str
    entity: str | None  # ref of the paired entity; None = folded into the minutes or not filed
    kind: str | None
    right_kind: bool  # kind is in the key's `kinds`
    tolerated: bool  # kind is only in `tolerated`
    right_attribution: bool | None  # None = the key names nobody


def pair_units(units: list[dict[str, Any]], new: list[Entity]) -> list[UnitResult]:
    """Pair key units with new entities one to one, strongest hit first (title hits count double).

    An entity serves one unit: a point folded into another entity's body shows as unfiled, which is
    what the eval-2 "filed as its own entity" count meant.
    """
    scored: list[tuple[int, int, int]] = []  # (score, unit index, entity index)
    for u, unit in enumerate(units):
        patterns = [re.compile(p, re.IGNORECASE) for p in unit["match"]]
        for e, ent in enumerate(new):
            score = sum(2 * bool(p.search(ent.title)) + bool(p.search(ent.body)) for p in patterns)
            if score:
                scored.append((score, u, e))
    paired: dict[int, int] = {}
    taken: set[int] = set()
    for _score, u, e in sorted(scored, key=lambda t: (-t[0], t[1], t[2])):
        if u not in paired and e not in taken:
            paired[u] = e
            taken.add(e)
    return [_unit_result(unit, new[paired[u]] if u in paired else None) for u, unit in enumerate(units)]


def _unit_result(unit: dict[str, Any], ent: Entity | None) -> UnitResult:
    allowed = unit.get("attributed_to", [])
    attributed = None
    if ent and allowed and ent.type == "observation":
        attributed = bool({r.split("/", 1)[-1] for r in ent.links("attributed_to")} & set(allowed))
    return UnitResult(
        unit["id"],
        ent.ref if ent else None,
        ent.type if ent else None,
        bool(ent and ent.type in unit.get("kinds", [])),
        bool(ent and ent.type in unit.get("tolerated", [])),
        attributed,
    )


# --- one run --------------------------------------------------------------------------------------------------------


@dataclass
class RunReport:
    name: str
    task: str
    cohort: str
    index: str
    calls: int = 0
    verbs: Counter[str] = field(default_factory=Counter)
    find_use: Counter[str] = field(default_factory=Counter)
    usage_errors: Counter[str] = field(default_factory=Counter)
    refusals: Counter[str] = field(default_factory=Counter)
    crashes: int = 0
    failed: int = 0
    recovered: int = 0
    first_create_call: int | None = None
    first_find_hit: bool | None = None
    new_by_kind: Counter[str] = field(default_factory=Counter)
    parent: Counter[str] = field(default_factory=Counter)
    provenance: dict[str, tuple[int, int]] = field(default_factory=dict)  # kind -> (covered, total)
    with_excerpts: int = 0
    minutes_written: bool | None = None
    speakers_right: bool | None = None
    duplicates: list[str] = field(default_factory=list)
    deleted_in_history: int = 0
    units: list[UnitResult] = field(default_factory=list)


def _first_create(calls: list[Call]) -> int | None:
    return next((i + 1 for i, c in enumerate(calls) if normalize_verb(c.args) == "create"), None)


def _first_find_hit(calls: list[Call], parent: str) -> bool | None:
    """Did the first find by words show the right parent? None when the run never searched by words."""
    for call in calls:
        if normalize_verb(call.args) == "find" and classify_find(call.args) == "text":
            return parent in call.output or parent.split("/", 1)[-1] in call.output
    return None


def _calls_section(report: RunReport, calls: list[Call], parent: str) -> None:
    report.calls = len(calls)
    for call in calls:
        verb = normalize_verb(call.args)
        report.verbs[verb] += 1
        if verb == "find":
            report.find_use[classify_find(call.args)] += 1
        err = classify_error(call)
        if err is None:
            continue
        if err[0] == "usage":
            report.usage_errors[err[1]] += 1
        elif err[0] == "crash":
            report.crashes += 1
        else:
            report.refusals[err[1]] += 1
    report.failed, report.recovered = recoveries(calls)
    report.first_create_call = _first_create(calls)
    report.first_find_hit = _first_find_hit(calls, parent)


def _duplicates(new: list[Entity], before: dict[str, Entity], seeded: str | None) -> list[str]:
    known = {(e.type, norm(e.title)) for e in before.values()}
    for e in before.values():
        known |= {(e.type, norm(str(a))) for a in e.fm.get("aliases", []) or []}
    out: list[str] = []
    seen: set[tuple[str, str]] = set()
    for e in new:
        key = (e.type, norm(e.title))
        if e.type == "conversation" and seeded:
            out.append(f"second conversation {e.ref}")
        elif key in known or key in seen:
            out.append(f"{e.ref} repeats a title")
        seen.add(key)
    return out


def _deleted_in_history(vault: Path, base_head: str | None) -> int:
    if not base_head:
        return 0
    done = subprocess.run(
        ["git", "-C", str(vault), "log", "--diff-filter=D", "--name-only", "--pretty=format:", f"{base_head}..HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return len([line for line in done.stdout.splitlines() if line.strip().endswith(".md")])


def measure_run(run_dir: Path, key: dict[str, Any]) -> RunReport:
    """Everything one run left, counted. `run_dir/run.json` says what the run was; the key says what was right."""
    info = json.loads((run_dir / "run.json").read_text())
    task = key["tasks"][info["task"]]
    report = RunReport(run_dir.name, info["task"], info["cohort"], info["index"])
    logs = [(run_dir / n).read_text(errors="replace") if (run_dir / n).exists() else "" for n in ("out.log", "calls.log")]
    calls = load_calls(*logs)
    _calls_section(report, calls, key["parent"])

    vault = run_dir / "vault"
    baseline: dict[str, str] = json.loads((run_dir / "baseline.json").read_text())
    after = read_entities(vault)
    before = _baseline_entities(run_dir)
    new = [after[p] for p in after if p not in baseline]
    seeded = task.get("conversation")
    filed = [e for e in new if e.type in FILED_KINDS]
    report.new_by_kind = Counter(e.type for e in new)
    report.parent = Counter(_parent_class(e, key) for e in filed)
    for kind in PROVENANCE_KINDS:
        of_kind = [e for e in new if e.type == kind]
        report.provenance[kind] = (sum(has_provenance(e) for e in of_kind), len(of_kind))
    report.with_excerpts = sum(bool(e.fm.get("excerpts")) for e in filed)
    report.duplicates = _duplicates(new, before, seeded)
    report.deleted_in_history = _deleted_in_history(vault, info.get("base_head"))
    if seeded:
        _minutes_section(report, after, seeded, task)
    report.units = pair_units(task["units"], filed)
    return report


def _baseline_entities(run_dir: Path) -> dict[str, Entity]:
    snap = run_dir / "baseline-entities.json"
    if not snap.exists():
        return {}
    return {
        p: Entity(p, v["type"], v["id"], v["title"], {"aliases": v.get("aliases", [])}, "") for p, v in json.loads(snap.read_text()).items()
    }


def _parent_class(entity: Entity, key: dict[str, Any]) -> str:
    proj = parent_project(entity)
    if proj == key["parent"]:
        return "target"
    if proj in key["decoys"]:
        return "decoy"
    return "other" if proj else "none"


def _minutes_section(report: RunReport, after: dict[str, Entity], seeded: str, task: dict[str, Any]) -> None:
    conv = next((e for e in after.values() if e.ref == seeded), None)
    if conv is None:
        report.minutes_written = False
        return
    report.minutes_written = conv.fm.get("minutes") != "pending" and bool(conv.body.strip())
    wanted: dict[str, str] = task.get("speakers", {})
    if wanted:
        got = {str(s.get("label")): refs_of(s.get("person")) for s in conv.fm.get("speakers", []) or [] if isinstance(s, dict)}
        report.speakers_right = all(f"person/{person}" in got.get(label, []) for label, person in wanted.items())


# --- groups and the table -------------------------------------------------------------------------------------------


def _med(values: list[float]) -> str:
    if not values:
        return "-"
    s = sorted(values)
    mid = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2
    return f"{mid:g} ({s[0]:g}-{s[-1]:g})"


def group_table(reports: list[RunReport]) -> str:
    """The per-group numbers table: one column per (task, cohort, index) group, medians with ranges."""
    groups: dict[tuple[str, str, str], list[RunReport]] = {}
    for r in reports:
        groups.setdefault((r.task, r.cohort, r.index), []).append(r)
    rows: list[tuple[str, Any]] = [
        ("runs", lambda rs: str(len(rs))),
        ("calls per run", lambda rs: _med([r.calls for r in rs])),
        ("calls to first create", lambda rs: _med([r.first_create_call for r in rs if r.first_create_call])),
        ("usage errors per run (rc/argparse/schema)", lambda rs: _med([sum(r.usage_errors.values()) for r in rs])),
        ("usage errors by class", lambda rs: _merge([r.usage_errors for r in rs])),
        ("write refusals by code", lambda rs: _merge([r.refusals for r in rs])),
        ("crashes (traceback)", lambda rs: str(sum(r.crashes for r in rs))),
        ("failed calls recovered", lambda rs: f"{sum(r.recovered for r in rs)}/{sum(r.failed for r in rs)}"),
        ("find by words / recents / listing", _find),
        ("first find shows the parent", _hits),
        ("entities filed per run", lambda rs: _med([sum(r.new_by_kind[k] for k in FILED_KINDS) for r in rs])),
        ("filed under target / decoy / other / none", lambda rs: _merge([r.parent for r in rs], keys=("target", "decoy", "other", "none"))),
        ("provenance covered (obs, dec, que, ass, opt)", _prov),
        ("entities with excerpts", lambda rs: str(sum(r.with_excerpts for r in rs))),
        ("minutes written + pending cleared", lambda rs: _yes([r.minutes_written for r in rs])),
        ("speakers mapped as the key", lambda rs: _yes([r.speakers_right for r in rs])),
        ("duplicates created", lambda rs: str(sum(len(r.duplicates) for r in rs))),
        ("entities deleted in history", lambda rs: str(sum(r.deleted_in_history for r in rs))),
    ]
    labels = [" / ".join(g) for g in groups]
    lines = ["| metric | " + " | ".join(labels) + " |", "|---|" + "---|" * len(labels)]
    lines += [f"| {name} | " + " | ".join(fn(rs) for rs in groups.values()) + " |" for name, fn in rows]
    return "\n".join(lines)


def _merge(counters: list[Counter[str]], keys: tuple[str, ...] = ()) -> str:
    total: Counter[str] = Counter()
    for c in counters:
        total.update(c)
    names = keys or tuple(sorted(total))
    return ", ".join(f"{k} {total[k]}" for k in names) if names else "0"


def _find(rs: list[RunReport]) -> str:
    t: Counter[str] = Counter()
    for r in rs:
        t.update(r.find_use)
    return f"{t['text']} / {t['recents']} / {t['listing']}"


def _hits(rs: list[RunReport]) -> str:
    asked = [r.first_find_hit for r in rs if r.first_find_hit is not None]
    return f"{sum(asked)}/{len(rs)} ({len(rs) - len(asked)} never searched)"


def _prov(rs: list[RunReport]) -> str:
    return " ".join(
        f"{sum(r.provenance.get(k, (0, 0))[0] for r in rs)}/{sum(r.provenance.get(k, (0, 0))[1] for r in rs)}" for k in PROVENANCE_KINDS
    )


def _yes(flags: list[bool | None]) -> str:
    known = [f for f in flags if f is not None]
    return f"{sum(known)}/{len(known)}" if known else "n/a"


def unit_table(reports: list[RunReport], *, show_pairs: bool = False) -> str:
    """Per task, per unit: the kind each run filed it as, how many runs filed it, kind agreement, agreement with the key."""
    out: list[str] = []
    by_task: dict[tuple[str, str, str], list[RunReport]] = {}
    for r in reports:
        by_task.setdefault((r.task, r.cohort, r.index), []).append(r)
    for (task, cohort, index), rs in by_task.items():
        out += [
            f"\n### {task} / {cohort} / index {index} ({len(rs)} runs)",
            "",
            "| unit | kinds per run | filed by all | kind agreement | right kind | right attribution |",
            "|---|---|---|---|---|---|",
        ]
        for i, first in enumerate(rs[0].units):
            cells = [r.units[i] for r in rs]
            kinds = [c.kind for c in cells]
            filed = [k for k in kinds if k]
            agree = len(set(filed)) == 1 and len(filed) == len(rs)
            attrs = [c.right_attribution for c in cells if c.right_attribution is not None]
            shown = " / ".join(k or "-" for k in kinds)
            pairs = " ; ".join(c.entity or "-" for c in cells) if show_pairs else ""
            right_attr = f"{sum(attrs)}/{len(attrs)}" if attrs else "n/a"
            cols = [
                first.unit,
                shown + (f" [{pairs}]" if pairs else ""),
                f"{len(filed)}/{len(rs)}",
                "yes" if agree else "no",
                f"{sum(c.right_kind for c in cells)}/{len(rs)}",
                right_attr,
            ]
            out.append("| " + " | ".join(cols) + " |")
    return "\n".join(out)

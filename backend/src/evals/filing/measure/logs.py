"""The two logs a run writes: `calls.log` and `out.log`, parsed, and the calls classified."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ruamel.yaml import YAML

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

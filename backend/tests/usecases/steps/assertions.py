"""Then: what the actor sees (STEPS.md). `the call is refused with "{code}"` is the shelf's
(`a2effect.testing.steps`, imported by the conftest)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

from json_match import MISSING, as_text, compare, dig, matches
from pytest_bdd import given, parsers, then

from tests._helpers import as_list, as_map, as_str, maps
from tests._helpers import dig as dig_into
from tests.usecases.steps.jobs import job_runs
from tests.usecases.steps.owner import output_json, place_path

if TYPE_CHECKING:
    from collections.abc import Mapping

    from mcp_steps import JsonObject

    from tests.usecases.conftest import Agent

#: The `{subject}` values (STEPS.md), and their `field "<path>"` forms.
_SUBJECT = (
    r'the (?P<subject>result|refusal|entity "[^"]+"|tool list|output|exit code|spoke status|server status|server log'
    r'|server start count|menu bar|job "[^"]+" run count|last run of "[^"]+"|fake "[^"]+" log'
    r'|(?:vault|config home|home|inbox|calls folder|attachment) file "[^"]+")'
    r'(?: field "(?P<path>[^"]*)")?'
)
_OP = r"(?P<op>is not|is more than|is|does not contain|contains|starts with|ends with)"
_QUOTED = re.compile(r'"([^"]*)"')


def _subject(agent: Agent, subject: str, path: str | None) -> tuple[object, str | None]:
    """The value the subject names, and the ref whose version `$version_read` means."""
    ref: str | None = None
    value: object
    quoted = (_QUOTED.findall(subject) or [""])[0]
    if subject == "result":
        value = agent.last
    elif subject == "refusal":
        assert agent.error is not None, f"the call was not refused: {agent.last}"
        value = agent.error
    elif subject == "tool list":
        value = agent.tool_list()
    elif subject == "output":
        assert agent.output is not None, "the owner ran nothing"
        value = output_json(agent) if path else agent.output[0] + agent.output[1]
    elif subject == "exit code":
        assert agent.output is not None, "the owner ran nothing"
        value = agent.output[2]
    elif subject.startswith("fake "):
        log = agent.bin / f"{quoted}.log"
        value = log.read_text(encoding="utf-8") if log.exists() else ""
    elif subject == "server log":
        value = (agent.root / "serve.log").read_text(encoding="utf-8")
    elif subject.endswith(" run count"):
        value = len(job_runs(agent, quoted))
    elif subject.startswith("last run of "):
        runs = job_runs(agent, quoted)
        assert runs, f"the job {quoted} never ran"
        value = runs[-1]
    elif subject.startswith("entity "):
        ref = quoted
        value = agent.entity(quoted)
    elif " file " in subject:
        target = place_path(agent, subject.split(" file ", maxsplit=1)[0], quoted)
        assert target.exists(), f"no file {target}"
        value = target.read_text(encoding="utf-8")
    else:
        kept: Mapping[str, object] = agent.extra
        entry = kept[subject]
        value = entry() if callable(entry) else entry
    return (dig(value, path) if path else value), ref


def _absent_is_empty(op: str, expected: str) -> bool:
    """Whether an absent field satisfies ``<op> "<expected>"``: it is not, and does not contain,
    anything, and it is the empty text."""
    return op in {"is not", "does not contain"} or (op == "is" and expected == "")


@then(parsers.re(_SUBJECT + " " + _OP + r' "(?P<value>[^"]*)"'))
def _compare(agent: Agent, subject: str, path: str | None, op: str, value: str) -> None:
    actual, ref = _subject(agent, subject, path)
    expected = agent.substitute(value, ref)
    if actual is MISSING and _absent_is_empty(op, expected):
        return  # a reply leaves out what is empty (a2kay-wl94.22): an absent field is an empty one
    assert actual is not MISSING, f"the {subject} has no {path!r}"
    diagnostic = f"; stdout, stderr, exit code: {agent.output!r}" if subject == "exit code" else ""
    assert compare(actual, op, expected), f"the {subject} {path or ''}: {as_text(actual)!r} {op} {expected!r} is false{diagnostic}"


@then(parsers.re(_SUBJECT + r" has (?P<count>\d+) items?"))
def _has_items(agent: Agent, subject: str, path: str | None, count: str) -> None:
    actual, _ = _subject(agent, subject, path)
    actual = [] if actual is MISSING else actual  # a reply leaves out an empty list
    assert isinstance(actual, list), f"the {subject} {path or ''} is not a list: {actual!r}"
    assert len(actual) == int(count), f"{len(actual)} items, not {count}: {actual!r}"


@then(parsers.re(_SUBJECT + r" is (?P<presence>set|not set)"))
def _presence(agent: Agent, subject: str, path: str | None, presence: str) -> None:
    actual, _ = _subject(agent, subject, path)
    is_set = actual is not MISSING and actual is not None
    assert is_set == (presence == "set"), f"the {subject} {path or ''} is {actual!r}"


@then(parsers.re(_SUBJECT + r" is under (?P<budget>\d+) bytes"))
def _under_budget(agent: Agent, subject: str, path: str | None, budget: str) -> None:
    actual, _ = _subject(agent, subject, path)
    assert actual is not MISSING, f"the {subject} has no {path!r}"
    # What the client is sent: a text as itself, anything else as the compact JSON the wire carries.
    text = actual if isinstance(actual, str) else json.dumps(actual, separators=(",", ":"), ensure_ascii=False)
    size = len(text.encode("utf-8"))
    assert size < int(budget), f"the {subject} {path or ''} is {size} bytes, not under {budget}"


@then(parsers.re(_SUBJECT + " matches:"))
def _matches(agent: Agent, subject: str, path: str | None, docstring: str) -> None:
    actual, ref = _subject(agent, subject, path)
    expected = agent.substitute(json.loads(docstring), ref)
    assert matches(expected, actual), f"the {subject} does not match {expected}:\n{json.dumps(actual, indent=1)}"


@then(parsers.parse('the results are "{refs}"'))
def _results_are(agent: Agent, refs: str) -> None:
    assert agent.error is None, f"the find was refused: {agent.error}"
    assert [row["ref"] for row in agent.found] == refs.split(", ")


@then(parsers.re(r'"(?P<ref>[^"]+)" (?P<is_>is not|is) among the results'))
def _among(agent: Agent, ref: str, is_: str) -> None:
    refs = [row["ref"] for row in agent.found]
    assert (ref in refs) == (is_ == "is"), f"{ref} {is_} among {refs}"


@then(parsers.parse('the first result is "{ref}"'))
def _first_is(agent: Agent, ref: str) -> None:
    assert agent.found, "find returned nothing"
    assert agent.found[0]["ref"] == ref


@then("nothing is found")
def _nothing(agent: Agent) -> None:
    assert agent.error is None, f"the find was refused: {agent.error}"
    assert agent.found == []


@then(parsers.parse('the section text contains "{text}"'))
def _section_has(agent: Agent, text: str) -> None:
    assert agent.last is not None, f"the read was refused: {agent.error}"
    assert text in as_str(agent.last.get("body", ""))


@then(parsers.parse('the section text does not contain "{text}"'))
def _section_lacks(agent: Agent, text: str) -> None:
    assert agent.last is not None, f"the read was refused: {agent.error}"
    assert text not in as_str(agent.last.get("body", ""))


@then(parsers.parse('the refusal allows "{allowed}"'))
def _refusal_allows(agent: Agent, allowed: str) -> None:
    assert agent.error is not None
    assert dig_into(agent.error, "details", "allowed") == allowed.split(", ")


@then(parsers.parse('the refusal carries the current title "{title}"'))
def _refusal_current(agent: Agent, title: str) -> None:
    assert agent.error is not None
    assert dig_into(agent.error, "details", "current", "title") == title


@then("the refusal carries the current digest but not the body")
def _refusal_current_digest(agent: Agent) -> None:
    assert agent.error is not None
    current = as_map(dig_into(agent.error, "details", "current"))
    assert "body" not in current, "a version_conflict never returns the body (a2kay-ba8o.25)"
    assert len(as_str(current["body_sha256"])) == 64


@then(parsers.parse('the refusal suggests "{values}"'))
def _refusal_suggests(agent: Agent, values: str) -> None:
    assert agent.error is not None, f"the call was not refused: {agent.last}"
    details = as_map(agent.error.get("details", {}))
    offered: set[str] = set(map(str, as_list(details.get("allowed", []))))
    for finding in maps(details.get("findings", [])):
        offered |= set(map(str, as_list(finding.get("allowed", []))))
    offered |= {str(c["ref"]) for c in as_list(details.get("candidates", [])) if isinstance(c, dict) and "ref" in c}
    missing = [v for v in values.split(", ") if v not in offered]
    assert not missing, f"{missing} not suggested; the refusal offers {sorted(offered)}: {agent.error}"


@then(parsers.parse('"{ref}" does not exist'))
def _gone(agent: Agent, ref: str) -> None:
    out = agent.peek(ref)
    assert "error" in out, f"{ref} still reads: {out.get('ref')}"
    assert as_map(out["error"])["code"] == "not_found", out["error"]


@then(parsers.parse('"{ref}" has attachment "{name}" of type "{media_type}"'))
def _has_attachment(agent: Agent, ref: str, name: str, media_type: str) -> None:
    atts = {a["name"]: a for a in maps(as_map(agent.entity(ref)["meta"]).get("attachments", []))}
    assert name in atts, f"{ref} has no {name}: {list(atts)}"
    assert atts[name]["media_type"] == media_type


@then(parsers.re(r'"(?P<ref>[^"]+)" has (?P<count>\d+) attachments?'))
def _attachment_count(agent: Agent, ref: str, count: str) -> None:
    assert len(as_list(as_map(agent.entity(ref)["meta"]).get("attachments", []))) == int(count)


@then("the text is:")
def _text_is(agent: Agent, docstring: str) -> None:
    assert agent.last is not None, f"the read was refused: {agent.error}"
    assert agent.last["text"] == docstring + "\n"


@then("every part in the outline reads back the whole body, none repeated")
def _outline_reads_back(agent: Agent) -> None:
    assert agent.last is not None, f"the read was refused: {agent.error}"
    ref = str(agent.last["ref"])
    ids = [str(part["id"]) for part in maps(agent.last["outline"])]
    assert len(ids) == len(set(ids)), f"an id is repeated: {ids}"
    parts = [as_str(agent.ok("read", {"ref": ref, "section": i})["body"]) for i in ids]
    assert "".join(parts) == agent.bodies[ref]


@then("the text starts on the line after the last read")
def _next_window(agent: Agent) -> None:
    before, now = agent.attachment_reads[-2:]
    end = int(str(before["lines"]).split("-")[-1])
    assert int(str(now["lines"]).split("-")[0]) == end + 1, f"{before['lines']} then {now['lines']}"


@then(parsers.parse("the embedder computed {n:d} texts since the last check"))
@then(parsers.parse("the embedder computed {n:d} text since the last check"))
def _embedder_computed(agent: Agent, n: int) -> None:
    got = agent.embedded()
    assert got == n, got


@then("the embedder computed nothing since the last check")
def _embedder_computed_nothing(agent: Agent) -> None:
    assert agent.embedded() == 0


@given("the embedder computed texts since the last check")
@then("the embedder computed texts since the last check")
def _embedder_computed_some(agent: Agent) -> None:
    assert agent.embedded() > 0


@then("the search index and the embed cache are files in the config home, outside the vault")
def _derived_in_config_home(agent: Agent) -> None:
    layout = agent.c.layout
    config = Path(os.environ["A2KAY_CONFIG_HOME"])
    for derived in (layout.search_db, layout.embed_cache):
        assert derived.is_file(), derived
        assert derived.is_relative_to(config), derived
        assert not derived.is_relative_to(agent.vault), derived


@then(parsers.parse('all "{count}" catalog entries are reachable without repetition'))
def _catalog_pages(agent: Agent, count: str) -> None:
    seen: set[str] = set()
    revisions: set[str] = set()
    for _ in range(int(count) + 1):
        last = agent.reply()
        page = as_map(last["catalog"])
        items = maps(page["items"])
        assert len(items) <= 8
        assert len(json.dumps(last, ensure_ascii=False)) <= 2050
        revisions.add(as_str(page["revision"]))
        for item in items:
            name = as_str(item["name"])
            assert name not in seen
            seen.add(name)
        if not page.get("next"):
            break
        following = as_map(page["next"])
        agent.ok(as_str(following["tool"]), as_map(following["args"]))
    assert len(revisions) == 1
    assert len(seen) == int(count)


@then(parsers.parse('all "{count}" entries of the "{view}" view are reachable without repetition'))
def _view_pages(agent: Agent, count: str, view: str) -> None:
    seen: set[str] = set()
    for _ in range(int(count) + 1):
        last = agent.reply()
        rows = maps(as_map(last[view])[view])
        assert len(rows) <= 8
        for row in rows:
            key = as_str(row.get("id", row.get("name")))
            assert key not in seen
            seen.add(key)
        following = last.get("next_call")
        if following is None:
            break
        following = as_map(following)
        agent.ok(as_str(following["tool"]), as_map(following["args"]))
    assert len(seen) == int(count)


def _shared(result: JsonObject, pool: str, picked: object) -> list[object]:
    """The definitions of ``result[pool]`` that the indexes in ``picked`` name."""
    out: list[object] = []
    for i in as_list(picked):
        assert isinstance(i, int), f"{pool} is indexed by position, got {i!r}"
        out.append(as_list(result[pool])[i])
    return out


def _expanded_kind_contracts(result: JsonObject) -> list[JsonObject]:
    expanded: list[JsonObject] = []
    for source in maps(result["kinds"]):
        card = dict(source)
        fields = [*as_list(card.get("fields", [])), *_shared(result, "shared_fields", card.pop("shared_fields", []))]
        if fields:
            card["fields"] = {as_str(as_map(field)["name"]): field for field in fields}
        for section in ("filters", "relationships"):
            queries = [*as_list(card.get(section, [])), *_shared(result, "shared_queries", card.pop(f"shared_{section}", []))]
            if queries:
                card[section] = {as_str(as_map(query)["name"]): query for query in queries}
        for section in ("parents", "children"):
            if section in card:
                card[section] = {as_str(item["kind"]): item for item in maps(card[section])}
        expanded.append(card)
    return expanded


@then("the combined intro is exactly the requested read and write disclosure for:")
def _exact_contract_union(agent: Agent, docstring: str) -> None:
    kinds = json.loads(docstring)
    combined = agent.reply()
    assert combined["complete"] is True
    assert [card["kind"] for card in maps(combined["kinds"])] == kinds
    assert not {"kind", "user", "stats", "catalog"} & combined.keys()
    reading = agent.ok("intro", {"kinds": kinds, "purpose": "read"})
    writing = agent.ok("intro", {"kinds": kinds, "purpose": "write"})
    assert reading["complete"] is True and writing["complete"] is True
    assert combined.get("global_rules") == writing.get("global_rules")
    expected_guidance = set(as_list(reading.get("plugin_guidance", []))) | set(as_list(writing.get("plugin_guidance", [])))
    assert set(as_list(combined.get("plugin_guidance", []))) == expected_guidance
    assert len(as_list(combined.get("plugin_guidance", []))) == len(expected_guidance)
    for actual, read, write in zip(
        _expanded_kind_contracts(combined), _expanded_kind_contracts(reading), _expanded_kind_contracts(writing), strict=True
    ):
        expected = write | read
        for key in ("fields", "filters", "relationships", "parents", "children"):
            if key in read or key in write:
                expected[key] = {**as_map(write.get(key, {})), **as_map(read.get(key, {}))}
        assert actual == expected
    for section in ("shared_fields", "shared_queries"):
        definitions = [json.dumps(value, sort_keys=True) for value in as_list(combined.get(section, []))]
        assert len(definitions) == len(set(definitions))
    agent.last = combined

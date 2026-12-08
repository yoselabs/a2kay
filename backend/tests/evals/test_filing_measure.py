"""The measurement parsers, on logs shaped like the ones the wrapper and the MCP tap write (fast, in the gate)."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from evals.filing import AnswerKey, Unit, mcp_tap
from evals.filing.__main__ import main
from evals.filing.measure import (
    Call,
    Entity,
    classify_error,
    classify_find,
    hash_tree,
    load_calls,
    measure_run,
    normalize_verb,
    pair_units,
    parse_calls_log,
    parse_out_log,
    read_entities,
    recoveries,
    refs_of,
    split_frontmatter,
)
from evals.filing.runs import commit_housekeeping

_OUT = """=== rc=0 args=intro
{"map":{}}
=== rc=2 args=find order=-when limit=20
usage: a2kay [-h]
a2kay: error: unrecognized arguments: order=-when limit=20
=== rc=2 args=entity update --ref conversation/x --body-file /tmp/m.md
Input error (invalid_argument): attachment_path_not_allowed: /tmp/m.md is outside the folders
=== rc=0 args=entity update --ref conversation/x --body-file m.md
{"ref":"conversation/x"}
=== rc=77 args=entity delete --ref observation/o
Not allowed (referenced_required): referenced_required: observation/o

Hint: remove each link
"""


def test_parse_calls_log_keeps_arguments_with_newlines_and_spaces() -> None:
    log = "intro\0\n" + "entity\0create\0--body\0line one\nline two\0\n"
    assert parse_calls_log(log) == [["intro"], ["entity", "create", "--body", "line one\nline two"]]


def test_parse_out_log_splits_blocks_and_keeps_multiline_output() -> None:
    calls = parse_out_log(_OUT)
    assert [c.rc for c in calls] == [0, 2, 2, 0, 77]
    assert calls[1].output.splitlines()[-1].endswith("limit=20")
    assert "Hint: remove each link" in calls[4].output


def test_load_calls_takes_exact_arguments_from_calls_log_when_counts_agree() -> None:
    out = "=== rc=0 args=entity create --body a\nb\nok\n"
    calls = load_calls(out, "entity\0create\0--body\0a\nb\0\n")
    assert calls[0].args == ["entity", "create", "--body", "a\nb"]
    assert load_calls(out, "")[0].args[0] == "entity"  # logs disagree: keep what out.log has


@pytest.mark.parametrize(
    ("args", "verb"),
    [
        (["intro"], "intro"),
        (["meta", "intro"], "intro"),
        (["intro", "kind=x"], "intro"),
        (["find", "--text", '"x"'], "find"),
        (["graph", "query", "--order=-when"], "find"),
        (["search", "lex", "x"], "find"),
        (["--json", "entity", "read", "--ref", "a/b"], "read"),
        (["read", "--ref", "a/b"], "read"),
        (["entity", "create", "--type", "org"], "create"),
        (["create", "--items", "[]"], "create"),
        (["entity", "update", "--ref", "a/b"], "update"),
        (["entity", "delete", "--ref", "a/b"], "delete"),
        (["meta", "feedback", "--text", "x"], "feedback"),
        (["graph", "--help"], "help"),
        (["frobnicate"], "other"),
        ([], "other"),
    ],
)
def test_normalize_verb_is_the_same_for_cli_and_mcp_spellings(args: list[str], verb: str) -> None:
    assert normalize_verb(args) == verb


@pytest.mark.parametrize(
    ("args", "use"),
    [
        (["find", "--text", '"fax lines"'], "text"),
        (["find", "text=ghost"], "text"),
        (["find", '{"text":"fax","limit":5}'], "text"),
        (["search", "lex", "fax"], "text"),
        (["find", "--order=-when", "--limit", "20"], "recents"),
        (["find", "order=-when"], "recents"),
        (["find", '{"order":"-when"}'], "recents"),
        (["find", "--type", "project"], "listing"),
        (["find", "--order", "title"], "listing"),
    ],
)
def test_classify_find_separates_search_from_recents_and_listing(args: list[str], use: str) -> None:
    assert classify_find(args) == use


@pytest.mark.parametrize(
    ("rc", "output", "expected"),
    [
        (0, '{"ok":true}', None),
        (2, "usage: a2kay\na2kay: error: unrecognized arguments: kind=x", ("usage", "unrecognized_arguments")),
        (2, "usage: a2kay graph\na2kay graph: error: argument <verb>: invalid choice: 'find'", ("usage", "invalid_choice")),
        (
            2,
            "usage: a2kay entity read\na2kay entity read: error: the following arguments are required: --ref",
            ("usage", "missing_required"),
        ),
        (2, "usage: x\nx: error: argument --candidates: ignored explicit argument 'false'", ("usage", "ignored_explicit_argument")),
        (2, "usage: x\nx: error: argument --fields: invalid JSON value", ("usage", "bad_json")),
        (
            2,
            "Input error (invalid_argument): attachment_path_not_allowed: /tmp/m.md is outside",
            ("refusal", "attachment_path_not_allowed"),
        ),
        (77, "Not allowed (referenced_required): referenced_required: observation/o", ("refusal", "referenced_required")),
        (2, "Input error (not_found): not_found: observation/x", ("refusal", "not_found")),
        (1, "Traceback (most recent call last):\n  File x\nAttributeError: 'list'", ("crash", "traceback")),
        (1, "Input validation error: 'ref' is a required property", ("usage", "mcp_schema")),
        (3, "something odd", ("refusal", "rc3")),
    ],
)
def test_classify_error_names_the_class_of_a_failure(rc: int, output: str, expected: tuple[str, str] | None) -> None:
    assert classify_error(Call(["x"], rc, output)) == expected


def test_a_refusal_the_vault_prints_with_rc_zero_is_still_a_refusal() -> None:
    # The CLI exits 0 on a batch answer that holds a refusal only when it is JSON; the text form carries rc != 0.
    assert classify_error(Call(["create"], 0, "Input error (validation_failed): validation_failed: wrong_type:decided_by")) == (
        "refusal",
        "validation_failed",
    )


def test_recoveries_counts_failures_followed_by_a_later_success_of_the_same_verb() -> None:
    calls = [
        Call(a, rc, o)
        for a, rc, o in (
            (["entity", "update", "--ref", "a/b"], 2, "Input error (invalid_argument): attachment_path_not_allowed: x"),
            (["entity", "update", "--ref", "a/b"], 0, "{}"),
            (["entity", "delete", "--ref", "a/b"], 77, "Not allowed (referenced_required): referenced_required: a/b"),
            (["find", "--bogus"], 2, "usage: x\nx: error: unrecognized arguments: --bogus"),
            (["find", "--text", '"x"'], 0, "{}"),
        )
    ]
    assert recoveries(calls) == (3, 2)


def test_refs_of_reads_wikilinks_plain_refs_and_lists() -> None:
    assert refs_of("[[person/a|Ann A]]") == ["person/a"]
    assert refs_of(["[[person/a|A]]", "org/b"]) == ["person/a", "org/b"]
    assert refs_of(None) == []


def test_split_frontmatter_reads_the_header_and_the_body() -> None:
    fm, body = split_frontmatter("---\ntitle: T\ntype: observation\nid: o\n---\n## Observed\nx\n") or ({}, "")
    assert fm["type"] == "observation"
    assert body.startswith("## Observed")
    assert split_frontmatter("no header") is None


def _obs(id_: str, title: str, body: str, who: str) -> Entity:
    return Entity(f"Projects/p/observations/{id_}.md", "observation", id_, title, {"attributed_to": [f"[[person/{who}|X]]"]}, body)


def test_pair_units_picks_the_entity_the_patterns_hit_hardest_and_checks_kind_and_attribution() -> None:
    units: list[Unit] = [
        {"id": "a", "text": "", "match": ["one-off"], "kinds": ["observation"], "attributed_to": ["alex"]},
        {"id": "b", "text": "", "match": ["fax"], "kinds": ["decision"], "tolerated": ["observation"], "attributed_to": []},
        {"id": "c", "text": "", "match": ["nothing here"], "kinds": ["question"], "attributed_to": []},
    ]
    new = [_obs("1", "A one-off PoC", "x", "alex"), _obs("2", "Dead numbers", "mostly fax lines", "sam")]
    a, b, c = pair_units(units, new)
    assert (a.kind, a.right_kind, a.right_attribution) == ("observation", True, True)
    assert (b.kind, b.right_kind, b.tolerated, b.right_attribution) == ("observation", False, True, None)
    assert (c.entity, c.right_kind) == (None, False)


def test_tap_writes_a_tools_call_in_the_cli_wrappers_format(tmp_path: Path) -> None:
    calls, out = tmp_path / "calls.log", tmp_path / "out.log"
    argv = mcp_tap.call_line("find", {"text": "fax"})
    mcp_tap.log_call(calls, out, argv, *mcp_tap.result_text({"result": {"content": [{"type": "text", "text": "hit"}], "isError": True}}))
    loaded = load_calls(out.read_text(), calls.read_text())
    assert loaded == [Call(["find", '{"text":"fax"}'], 1, "hit")]
    assert normalize_verb(loaded[0].args) == "find"
    assert classify_find(loaded[0].args) == "text"


def test_tap_forwards_a_stdio_session_and_logs_only_tool_calls(tmp_path: Path) -> None:
    server = tmp_path / "echo_server.py"
    server.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    m = json.loads(line)\n"
        "    r = {'jsonrpc': '2.0', 'id': m['id'], 'result': {'content': [{'type': 'text', 'text': 'pong ' + m['method']}]}}\n"
        "    print(json.dumps(r), flush=True)\n"
    )
    calls, out = tmp_path / "calls.log", tmp_path / "out.log"
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "intro", "arguments": {}}},
    ]
    done = subprocess.run(
        [sys.executable, str(Path(mcp_tap.__file__)), "--calls", str(calls), "--out", str(out), "--", sys.executable, str(server)],
        input="".join(json.dumps(m) + "\n" for m in lines),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert [json.loads(line)["id"] for line in done.stdout.splitlines()] == [1, 2]
    assert [c.args for c in load_calls(out.read_text(), calls.read_text())] == [["intro", "{}"]]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_KEY: AnswerKey = {
    "parent": "project/p",
    "decoys": [],
    "tasks": {
        "t": {
            "material": "",
            "conversation": "conversation/2026-10-09_15-00-00Z",
            "speakers": {},
            "units": [
                {"id": "scope", "text": "", "match": ["one-off"], "kinds": ["decision"]},
                {"id": "verified", "text": "", "match": ["verified"], "kinds": ["question"]},
            ],
        }
    },
}


def _run_folder(tmp_path: Path) -> Path:
    """A baseline vault holding a pending conversation and one numbered decision; then the agent's work on top."""
    run = tmp_path / "run"
    vault = run / "vault"
    conv = vault / "Conversations/2026/10/2026-10-09_15-00-00Z.md"
    _write(conv, "---\ntitle: Call\nminutes: pending\ntype: conversation\n---\n")
    _write(vault / "Projects/p/decisions/0020-old.md", "---\ntitle: Old\ntype: decision\n---\nold\n")
    run.joinpath("run.json").write_text(json.dumps({"task": "t", "cohort": "cli", "index": "built", "base_head": None}))
    run.joinpath("baseline.json").write_text(json.dumps(hash_tree(vault)))
    # what the agent did: numbered kinds carry no `id`, the number leads the file name; minutes written, pending cleared
    _write(vault / "Projects/p/decisions/0021-one-off-poc.md", "---\ntitle: One-off PoC\ntype: decision\n---\nOne-off.\n")
    _write(vault / "Projects/p/questions/22-verified.md", "---\ntitle: What is verified\ntype: question\n---\nverified?\n")
    _write(conv, "---\ntitle: Call\ntype: conversation\n---\n## Summary\nDone.\n")
    return run


def test_entities_without_an_id_field_take_the_id_their_file_name_carries(tmp_path: Path) -> None:
    run = _run_folder(tmp_path)
    refs = {e.ref for e in read_entities(run / "vault").values()}
    assert {"decision/21", "question/22", "decision/20", "conversation/2026-10-09_15-00-00Z"} <= refs


def test_measure_run_counts_numbered_kinds_pairs_them_and_sees_the_minutes(tmp_path: Path) -> None:
    report = measure_run(_run_folder(tmp_path), _KEY)
    assert report.new_by_kind == Counter({"decision": 1, "question": 1})
    assert [(u.unit, u.entity) for u in report.units] == [("scope", "decision/21"), ("verified", "question/22")]
    assert report.minutes_written is True


def test_commit_housekeeping_leaves_a_clean_tree_and_commits_once(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _write(tmp_path / ".gitignore", "x\n")
    _write(tmp_path / ".a2kay/plugin.yml", "a: 1\n")
    assert commit_housekeeping(tmp_path) is True
    assert subprocess.run(["git", "-C", str(tmp_path), "status", "--porcelain"], capture_output=True, text=True, check=True).stdout == ""
    assert commit_housekeeping(tmp_path) is False


def test_a_bare_run_says_skipped(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out-dir", ".eval/filing"]) == 0
    assert "SKIPPED" in capsys.readouterr().out

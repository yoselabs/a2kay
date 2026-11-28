"""Native argparse verb CLI (sunset-a2kit-dependency Phase 6b.2).

`a2kay.cli.verbs.main(argv)->int` replaces `a2kit.run(app)`: a two-level
`a2kay <slug> <leaf> [--flags]` CLI over `build_components()`, no a2kit. These pin
the observable contract:

  * a real verb round-trips (create → read) and renders its result to stdout;
  * flags honor the pydantic `Field(alias=)` — `--type`/`--id`, the deliberate
    divergence from a2kit's `--type-`/`--id-` (the a2kit-style flags are rejected);
  * a typed error maps to its `kind` exit code (input→2), prose on stderr;
  * argparse usage errors (unknown slug/leaf, missing required) exit 2;
  * the flag machinery itself (`bool`→paired flag, containers→one JSON flag) is the
    shelf's `verb-cli`, tested there.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.cli.verbs import main

if TYPE_CHECKING:
    from pathlib import Path


def _base(tmp_path: Path) -> list[str]:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    return ["--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c")]


def test_create_then_read_roundtrips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = ["entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--body", "Notes."]
    rc = main([*_base(tmp_path), *create])
    assert rc == 0
    capsys.readouterr()
    rc = main([*_base(tmp_path), "entity", "read", "--ref", "project/p1"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "Hello" in out
    json.loads(out)  # a single compact-JSON object


def test_a_finished_command_lets_go_of_the_vault(tmp_path: Path) -> None:
    # a2kay-zki9: run in a process that outlives it, a command left its stores and its
    # owner lock open. Every outcome closes them: success, a typed error, a usage error.
    import process_lock  # noqa: PLC0415

    assert main([*_base(tmp_path), "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--body", "Notes."]) == 0
    assert main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"]) == 2
    with pytest.raises(SystemExit):
        main([*_base(tmp_path), "entity", "nope"])
    # Only this test's vault: other tests in the same worker may hold their own locks.
    assert not [held for held in process_lock.held() if tmp_path in held.parents]


def test_not_found_exits_input_code_with_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"])
    assert rc == 2  # NotFoundError.kind == "input" → exit 2
    captured = capsys.readouterr()
    assert captured.err  # prose on stderr
    assert not captured.out  # nothing on stdout for the error path


@pytest.mark.parametrize(
    "flags",
    [
        ["--type", "project", "--rows", "compact"],  # a bare word where the flag is JSON-typed
        ["--type", '["project"]', "--rows", '"compact"'],  # JSON still parses as before
    ],
)
def test_a_json_flag_takes_a_plain_word(tmp_path: Path, capsys: pytest.CaptureFixture[str], flags: list[str]) -> None:
    base = _base(tmp_path)
    assert main([*base, "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--body", "Notes."]) == 0
    capsys.readouterr()
    assert main([*base, "graph", "query", *flags]) == 0
    assert "p1" in capsys.readouterr().out


def test_a_verb_that_takes_a_ref_takes_it_as_a_bare_word(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    base = _base(tmp_path)
    assert main([*base, "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--body", "Notes."]) == 0
    capsys.readouterr()
    reads = []
    for words in (["entity", "read", "project/p1"], ["entity", "read", "--ref", "project/p1"], ["read", "project/p1", "--outline"]):
        assert main([*base, *words]) == 0
        reads.append(capsys.readouterr().out)
    assert "Hello" in reads[0]
    assert reads[0] == reads[1]
    assert '"size"' in reads[2]


def test_attach_given_a_list_is_refused_not_a_traceback(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    attach = '[{"local_file": "a.txt"}, {"local_file": "b.txt"}]'
    base = _base(tmp_path)
    rc = main([*base, "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--attach", attach])
    assert rc == 2
    assert "one object, not a list" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("flag", "value"),
    [("--attach", '{"text": "hello"}'), ("--attach", '{"local_file": "a.txt", "colour": "red"}'), ("--body-file", '{"text": "hello"}')],
)
def test_a_malformed_attach_or_body_file_is_a_typed_refusal_not_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], flag: str, value: str
) -> None:
    rc = main([*_base(tmp_path), "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", flag, value])
    assert rc == 2
    err = capsys.readouterr().err
    assert "invalid_argument" in err
    assert "Traceback" not in err

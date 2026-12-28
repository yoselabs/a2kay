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
    json.loads(out)


def test_a_finished_command_lets_go_of_the_vault(tmp_path: Path) -> None:
    import process_lock  # noqa: PLC0415

    assert main([*_base(tmp_path), "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello", "--body", "Notes."]) == 0
    assert main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"]) == 2
    assert main([*_base(tmp_path), "entity", "nope"]) == 2
    assert not [held for held in process_lock.held() if tmp_path in held.parents]


def test_not_found_exits_input_code_with_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"])
    assert rc == 2
    captured = capsys.readouterr()
    assert captured.err
    assert not captured.out


@pytest.mark.parametrize(
    "flags",
    [
        ["--type", "project", "--rows", "compact"],
        ["--type", '["project"]', "--rows", "compact"],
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

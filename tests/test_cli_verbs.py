"""Native argparse verb CLI (sunset-a2kit-dependency Phase 6b.2).

`a2kay.cli.verbs.main(argv)->int` replaces `a2kit.run(app)`: a two-level
`a2kay <slug> <leaf> [--flags]` CLI over `build_components()`, no a2kit. These pin
the observable contract:

  * a real verb round-trips (create → read) and renders its result to stdout;
  * flags honor the pydantic `Field(alias=)` — `--type`/`--id`, the deliberate
    divergence from a2kit's `--type-`/`--id-` (the a2kit-style flags are rejected);
  * a typed error maps to its `kind` exit code (input→2), prose on stderr;
  * argparse usage errors (unknown slug/leaf, missing required) exit 2;
  * the flag machinery: `bool`→paired `--flag/--no-flag`, containers→one JSON flag.
"""

from __future__ import annotations

import argparse
import json
from typing import TYPE_CHECKING, Literal

import pytest

from a2kay.app import init_vault
from a2kay.cli.verbs import _add_verb_flags, _collect_kwargs, main

if TYPE_CHECKING:
    from pathlib import Path


def _base(tmp_path: Path) -> list[str]:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    return ["--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c")]


def test_create_then_read_roundtrips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    create = ["entity", "create", "--type", "project", "--id", "p1", "--title", "Hello"]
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
    from a2kay.core import owner_lock  # noqa: PLC0415

    assert main([*_base(tmp_path), "entity", "create", "--type", "project", "--id", "p1", "--title", "Hello"]) == 0
    assert main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"]) == 2
    with pytest.raises(SystemExit):
        main([*_base(tmp_path), "entity", "nope"])
    # Only this test's vault: other tests in the same worker may hold their own locks.
    assert not [held for held in owner_lock._REGISTRY if tmp_path in held.parents]


def test_not_found_exits_input_code_with_stderr(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([*_base(tmp_path), "entity", "read", "--ref", "project/ghost"])
    assert rc == 2  # NotFoundError.kind == "input" → exit 2
    captured = capsys.readouterr()
    assert captured.err  # prose on stderr
    assert not captured.out  # nothing on stdout for the error path


def test_a2kit_style_dashed_flags_are_rejected(tmp_path: Path) -> None:
    # The alias divergence: a2kay honors Field(alias) so it is --type/--id; a2kit's
    # --type-/--id- (derived from the raw param name) no longer exist.
    with pytest.raises(SystemExit) as exc:
        main([*_base(tmp_path), "entity", "create", "--type-", "project", "--id-", "p1", "--title", "Hello"])
    assert exc.value.code == 2


def test_unknown_slug_and_leaf_exit_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main([*_base(tmp_path), "nonesuch", "read"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        main([*_base(tmp_path), "entity", "nonesuch"])
    assert exc.value.code == 2


def test_missing_required_flag_exits_2(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main([*_base(tmp_path), "entity", "create", "--type", "project"])  # missing --title
    assert exc.value.code == 2


def test_list_returning_verb_renders_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([*_base(tmp_path), "ontology", "list_types"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert isinstance(payload, list)  # a JSON array of the registered kinds


# --- the flag machinery, exercised directly (no vault, no side effects) --------


def test_bool_param_becomes_a_paired_flag() -> None:
    async def sample(*, dry_run: bool = False) -> None: ...

    parser = argparse.ArgumentParser()
    _add_verb_flags(parser, sample)
    assert parser.parse_args(["--dry-run"]).dry_run is True
    assert parser.parse_args(["--no-dry-run"]).dry_run is False
    assert parser.parse_args([]).dry_run is False  # signature default


def test_container_param_is_one_json_flag() -> None:
    async def sample(*, frontmatter: dict | None = None) -> None: ...

    parser = argparse.ArgumentParser()
    specs = _add_verb_flags(parser, sample)
    ns = parser.parse_args(["--frontmatter", '{"a":1}'])
    kwargs = _collect_kwargs(ns, specs)
    assert kwargs["frontmatter"] == {"a": 1}  # JSON-decoded from the single flag


def test_int_and_optional_flags() -> None:
    async def sample(*, limit: int = 8, cursor: str | None = None) -> None: ...

    parser = argparse.ArgumentParser()
    specs = _add_verb_flags(parser, sample)
    ns = parser.parse_args(["--limit", "20"])
    kwargs = _collect_kwargs(ns, specs)
    assert kwargs["limit"] == 20  # coerced to int
    assert kwargs["cursor"] is None  # optional, unspecified → signature default


def test_a_json_flag_left_out_keeps_its_default() -> None:
    """`attachment --bound` defaults to "wire": the default is no JSON to decode (attachment-text-reads)."""

    async def sample(*, bound: Literal["wire", "store"] = "wire") -> None: ...

    parser = argparse.ArgumentParser()
    specs = _add_verb_flags(parser, sample)
    assert _collect_kwargs(parser.parse_args([]), specs) == {}
    assert _collect_kwargs(parser.parse_args(["--bound", '"store"']), specs) == {"bound": "store"}

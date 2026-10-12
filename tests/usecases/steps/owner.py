"""The owner's world and commands (STEPS.md): the folder, the CLI, files by hand, fakes."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from git_porcelain.testing import git
from pytest_bdd import given, parsers, then, when

from a2kay.__main__ import main as a2kay_main
from a2kay.app import init_vault
from a2kay.bootstrap import jobs as bundled_jobs
from a2kay.services.jobs.manifest import discover

if TYPE_CHECKING:
    from collections.abc import Generator

    from tests.usecases.conftest import Agent

#: Old enough that the inbox sweep counts a dropped file as settled.
_SETTLED_SECONDS = 3600
_PLACE = r"(?P<place>vault|config home|home|inbox|attachment)"
#: How long one owner command may take before the step fails instead of hanging.
_COMMAND_TIMEOUT = 180


def place_root(agent: Agent, place: str) -> Path:
    """The folder a `{place}` names (STEPS.md parameter types)."""
    if place == "vault":
        return agent.vault
    if place == "config home":
        return Path(os.environ["A2KAY_CONFIG_HOME"])
    if place == "home":
        return Path(os.environ["HOME"])
    if place == "inbox":
        return Path(os.environ["A2KAY_INBOX_DIR"])
    return agent.c.layout.vault_root


def place_path(agent: Agent, place: str, path: str) -> Path:
    """The file `path` names in `place`; an attachment is `<ref>/<name>`."""
    if place != "attachment":
        return place_root(agent, place) / path
    ref, _, name = path.rpartition("/")
    entity = agent.entity(ref)
    folder = agent.vault / str(entity["meta"]["attachments_dir"]) if "attachments_dir" in entity["meta"] else None
    if folder is None:
        found = [p for p in agent.vault.rglob(name) if p.is_file() and ".git" not in p.parts]
        assert len(found) == 1, f"attachment {path}: {found}"
        return found[0]
    return folder / name


# --- the owner's world ----------------------------------------------------------------


@given("an empty folder the owner works in")
def _empty_folder(agent: Agent) -> None:
    agent.vault.mkdir()


@given(parsers.re(r'a vault with (?P<jobs>no jobs|only the shipped job "(?P<keep>[^"]+)")'))
def _vault_with_jobs(agent: Agent, jobs: str, keep: str | None) -> None:
    # The owner's vault, under git as production keeps one, made as `a2kay init` makes it
    # but shipped with exactly the jobs the scenario names; committed whole, so boot
    # recovery finds nothing.
    agent.vault.mkdir()
    git(agent.vault, "init", "-q", "-b", "main")
    init_vault(vault_root=agent.vault, jobs=() if keep is None else (_shipped_job_file(keep),))
    git(agent.vault, "add", "-A")
    git(agent.vault, "commit", "-qm", "bootstrap")


def _shipped_job_file(name: str) -> str:
    """The stem of the bundled job file that declares the job `name`."""
    files = {r.meta.name: r.path.stem for r in discover(Path(bundled_jobs.__file__).parent) if r.meta is not None}
    assert name in files, f"no shipped job is named {name!r}: {sorted(files)}"
    return files[name]


@given(parsers.re(r'a fake "(?P<program>[^"]+)" on the path that exits (?P<code>\d+)'))
def _fake(agent: Agent, program: str, code: str, docstring: str | None = None) -> None:
    fake = agent.bin / program
    printed = f"cat <<'A2KAY_FAKE_OUT'\n{docstring}\nA2KAY_FAKE_OUT\n" if docstring else ""
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{fake}.log"\n{printed}exit {code}\n', encoding="utf-8")
    fake.chmod(0o755)


# --- what the owner does ----------------------------------------------------------------


def run_owner(agent: Agent, command: str) -> None:
    """Run `command` as the owner in the vault folder; remember stdout, stderr and the code.

    `git ...` runs git in the vault. `a2kay ...` runs the CLI in this process, as fast as a
    function call; while this process serves the vault it runs as a child process instead,
    as it would beside a real server (the owner lock lets this process's own calls through)."""
    # A shell expands `~`; the owner types it.
    argv = [str(Path(tok).expanduser()) if tok.startswith("~") else tok for tok in shlex.split(agent.substitute(command))]
    if argv[0] == "git":
        done = subprocess.run(["git", "-C", str(agent.vault), *argv[1:]], capture_output=True, text=True, check=False)
        agent.output = (done.stdout, done.stderr, done.returncode)
    elif argv[0] != "a2kay":
        msg = f"the owner runs only a2kay or git: {command}"
        raise AssertionError(msg)
    elif agent.serving:
        agent.output = agent.runner.run(_child(agent, argv[1:]))
    else:
        agent.output = _in_process(agent, argv[1:])


def _in_process(agent: Agent, argv: list[str]) -> tuple[str, str, int]:
    out, err = io.StringIO(), io.StringIO()
    agent.monkeypatch.chdir(agent.vault)
    code = 0
    with _open_terminal(), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            a2kay_main(argv)
        except SystemExit as exc:
            if exc.code is None or isinstance(exc.code, int):
                code = exc.code or 0
            else:
                print(exc.code, file=sys.stderr)
                code = 1
        except Exception:  # noqa: BLE001 — a process would print the traceback and exit 1
            traceback.print_exc()
            code = 1
    return out.getvalue(), err.getvalue(), code


@contextlib.contextmanager
def _open_terminal() -> Generator[None]:
    """Hold fd 0 open with nothing to read, as the owner's terminal is: a child that reads
    an inherited stdin waits on it (a2kay-eabf). pytest leaves `/dev/null` there, which
    hides that."""
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    os.close(read_end)
    try:
        yield
    finally:
        os.dup2(saved, 0)
        os.close(saved)
        os.close(write_end)


async def _child(agent: Agent, argv: list[str]) -> tuple[str, str, int]:
    # Awaited on the server's loop, so the server answers the child while it runs.
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "a2kay",
        *argv,
        cwd=agent.vault,
        env=dict(os.environ),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(proc.communicate(), _COMMAND_TIMEOUT)
    assert proc.returncode is not None
    return out.decode(), err.decode(), proc.returncode


@given(parsers.parse('the owner runs "{command}"'))
@when(parsers.parse('the owner runs "{command}"'))
def _owner_runs(agent: Agent, command: str) -> None:
    run_owner(agent, command)


def put_file(agent: Agent, place: str, path: str, text: str) -> Path:
    target = place_path(agent, place, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text + "\n" if text else "", encoding="utf-8")
    if place == "inbox":
        settled = time.time() - _SETTLED_SECONDS
        os.utime(target, (settled, settled))
    return target


@given(parsers.re(r'the owner puts the file "(?P<path>[^"]+)" in the ' + _PLACE + " containing:"))
@when(parsers.re(r'the owner puts the file "(?P<path>[^"]+)" in the ' + _PLACE + " containing:"))
def _owner_puts(agent: Agent, path: str, place: str, docstring: str = "") -> None:
    put_file(agent, place, path, docstring)
    if place == "vault":
        # What the file watcher sees in its next burst.
        agent.extra.setdefault("hand edits", []).append(path)


_LFS_POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {size}\n"


@given(
    parsers.re(
        r"the "
        + _PLACE
        + r' file "(?P<path>[^"]+)" is (?P<state>deleted|corrupted|over the size cap|still being written|a git-lfs pointer)'
    )
)
@when(
    parsers.re(
        r"the "
        + _PLACE
        + r' file "(?P<path>[^"]+)" is (?P<state>deleted|corrupted|over the size cap|still being written|a git-lfs pointer)'
    )
)
def _file_state(agent: Agent, place: str, path: str, state: str) -> None:
    from a2kay.services.files.attachments import _MAX_ATTACHMENT_BYTES  # noqa: PLC0415 — the cap the sweep applies

    target = place_path(agent, place, path)
    if state == "deleted":
        target.unlink()
    elif state == "corrupted":
        target.write_bytes(b"this is not a database\n" * 64)
    elif state == "over the size cap":
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as fh:
            fh.truncate(_MAX_ATTACHMENT_BYTES + 1)
        settled = time.time() - _SETTLED_SECONDS
        os.utime(target, (settled, settled))
    elif state == "still being written":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"PNG half")
    else:
        size = target.stat().st_size
        target.write_text(_LFS_POINTER.format(oid="0" * 64, size=size), encoding="utf-8")


# --- what the owner sees ----------------------------------------------------------------


@then(parsers.re(r"the " + _PLACE + r' (?P<holds>holds no|holds) "(?P<glob>[^"]+)"'))
def _holds(agent: Agent, place: str, holds: str, glob: str) -> None:
    root = place_root(agent, place)
    found = [p for p in root.glob(glob) if ".git" not in p.relative_to(root).parts]
    assert bool(found) == (holds == "holds"), f"the {place} {holds} {glob!r}: {found}"


def output_json(agent: Agent) -> object:
    assert agent.output is not None, "the owner ran nothing"
    try:
        return json.loads(agent.output[0])
    except json.JSONDecodeError as exc:
        msg = f"the output is not JSON: {agent.output}"
        raise AssertionError(msg) from exc

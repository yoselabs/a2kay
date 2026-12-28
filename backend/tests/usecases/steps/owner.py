"""The owner's world and commands (STEPS.md): the folder, the CLI, files by hand, fakes."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
import shlex
import shutil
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
from a2kay.services.history.sync.support import remote_lock
from a2kay.services.history.write_lock import git_write_lock
from tests._helpers import as_map, dig, untsv
from tests._vault import write_config

if TYPE_CHECKING:
    from collections.abc import Generator

    from tests.usecases.conftest import Agent

#: Old enough that the inbox sweep counts a dropped file as settled.
_SETTLED_SECONDS = 3600
_PLACE = r"(?P<place>vault|config home|home|inbox|calls folder|attachment)"
#: How long one owner command may take before the step fails instead of hanging.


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
    if place == "calls folder":
        return Path(os.environ["A2KAY_CALLS_DIR"])
    return agent.c.layout.vault_root


def place_path(agent: Agent, place: str, path: str) -> Path:
    """The file `path` names in `place`; an attachment is `<ref>/<name>`."""
    if place != "attachment":
        return place_root(agent, place) / path
    ref, _, name = path.rpartition("/")
    entity = agent.entity(ref)
    meta = as_map(entity["meta"])
    folder = agent.vault / str(meta["attachments_dir"]) if "attachments_dir" in meta else None
    if folder is None:
        found = [p for p in agent.vault.rglob(name) if p.is_file() and ".git" not in p.parts]
        assert len(found) == 1, f"attachment {path}: {found}"
        return found[0]
    return folder / name


# --- the owner's world ----------------------------------------------------------------


@given("an empty folder the owner works in")
def _empty_folder(agent: Agent) -> None:
    agent.vault.mkdir()


@given("the vault's config turns sensitivity on")
def _sensitivity_on(agent: Agent) -> None:
    # The product default is off (ADR 0077): a scenario about withheld content asks for it before the server opens the vault.
    write_config(agent.vault, "sensitivity: on\n")


@given("the owner works in another folder, with A2KAY_VAULT naming the vault")
def _another_folder(agent: Agent) -> None:
    # As in `docker exec a2kay a2kay sync`: the commands run outside the vault (ADR 0066).
    agent.monkeypatch.setenv("A2KAY_VAULT", str(agent.vault))
    agent.extra["workdir"] = agent.elsewhere


@given("a vault with no jobs")
def _vault_with_no_jobs(agent: Agent) -> None:
    # The owner's vault, under git as production keeps one, made as `a2kay init` makes it
    # (no job in it: a2kay's own run from its package, ADR 0080); committed whole, so boot
    # recovery finds nothing.
    agent.vault.mkdir()
    git(agent.vault, "init", "-q", "-b", "main")
    init_vault(vault_root=agent.vault)
    git(agent.vault, "add", "-A")
    git(agent.vault, "commit", "-qm", "bootstrap")


@given(parsers.re(r'a fake "(?P<program>[^"]+)" on the path that exits (?P<code>\d+)'))
def _fake(agent: Agent, program: str, code: str, docstring: str | None = None) -> None:
    fake = agent.bin / program
    printed = f"cat <<'A2KAY_FAKE_OUT'\n{docstring}\nA2KAY_FAKE_OUT\n" if docstring else ""
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{fake}.log"\n{printed}exit {code}\n', encoding="utf-8")
    fake.chmod(0o755)
    if program == "claude":
        # Only this explicitly installed fake may pass the suite's hermetic provider probe.
        agent.monkeypatch.setattr("any_llm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)


@given(parsers.parse('a fake "codex" on the path that answers in turn:'))
def _fake_codex(agent: Agent, docstring: str) -> None:
    """A `codex` shim that answers as `codex exec --json` does: one agent message per call, the docstring's answers
    (separated by a line `---`) in order, the last repeating. Its argv goes to the log, one line per call."""
    answers = [a.strip() for a in docstring.split("\n---\n")]
    fake = agent.bin / "codex"
    Path(f"{fake}.log").unlink(missing_ok=True)  # a new set of answers starts counting calls again
    for n, answer in enumerate(answers, start=1):
        events = [
            {"type": "thread.started", "thread_id": "t1"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"id": "i1", "type": "agent_message", "text": answer}},
            {"type": "turn.completed", "usage": {"input_tokens": 1, "cached_input_tokens": 0, "output_tokens": 1}},
        ]
        (agent.bin / f"codex.answer{n}").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    fake.write_text(
        f'#!/bin/sh\necho "$@" >> "{fake}.log"\nn=$(wc -l < "{fake}.log" | tr -d " ")\n'
        f'[ "$n" -gt {len(answers)} ] && n={len(answers)}\ncat "{fake}.answer$n"\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    agent.monkeypatch.setattr("any_llm.providers.codex_cli.CodexCliAdapter.available", lambda _self: True)


# --- what the owner does ----------------------------------------------------------------


def run_owner(agent: Agent, command: str) -> None:
    """Run `command` as the owner in their folder (the vault, unless they work in another);
    remember stdout, stderr and the code.

    `git ...` runs git in the vault. `a2kay ...` runs the CLI in this process, as fast as a
    function call. While a server serves the vault it runs on a worker thread, so the server
    (in this process or a child) answers it, and it goes to the server's CLI endpoint as it would
    beside a real one."""
    # A shell expands `~`; the owner types it.
    argv = [str(Path(tok).expanduser()) if tok.startswith("~") else tok for tok in shlex.split(agent.substitute(command))]
    if argv[0] == "git":
        with remote_lock(agent.vault), git_write_lock(agent.vault):
            done = subprocess.run(["git", "-C", str(agent.vault), *argv[1:]], capture_output=True, text=True, check=False)
        agent.output = (done.stdout, done.stderr, done.returncode)
    elif argv[0] != "a2kay":
        msg = f"the owner runs only a2kay or git: {command}"
        raise AssertionError(msg)
    elif agent.serving:
        agent.output = agent.runner.run(asyncio.to_thread(_in_process, agent, argv[1:]))
    else:
        agent.output = _in_process(agent, argv[1:])


def _in_process(agent: Agent, argv: list[str]) -> tuple[str, str, int]:
    out, err = io.StringIO(), io.StringIO()
    agent.monkeypatch.chdir(agent.workdir)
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


@given(parsers.re(r'the owner sets "(?P<name>[A-Z0-9_]+)" to "(?P<value>[^"]*)" in the environment'))
def _owner_sets_env(agent: Agent, name: str, value: str) -> None:
    agent.monkeypatch.setenv(name, value)


@given(parsers.re(r'the lock pins "(?P<dist>[^"]+)" at "(?P<version>[^"]+)"'))
def _lock_pins(agent: Agent, dist: str, version: str) -> None:
    from importlib import metadata  # noqa: PLC0415 — only this step reads installed versions

    pinned = metadata.version(dist) if version == "the installed version" else version
    lock = agent.root / "uv.lock"
    lock.write_text(f'version = 1\n\n[[package]]\nname = "{dist}"\nversion = "{pinned}"\n', encoding="utf-8")
    agent.monkeypatch.setenv("A2KAY_LOCK_FILE", str(lock))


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


@given(parsers.parse('the owner runs "{command}" with the version of "{ref}"'))
@when(parsers.parse('the owner runs "{command}" with the version of "{ref}"'))
def _owner_runs_with_version(agent: Agent, command: str, ref: str) -> None:
    """Read `ref` at the CLI, then run `command` with its ``{version}`` filled in (the verbs that need one: split, update)."""
    run_owner(agent, f"a2kay entity read --ref {ref}")
    assert agent.output is not None
    out, _err, code = agent.output
    assert code == 0, f"cannot read {ref}: {out}"
    version = json.loads(out)["meta"]["version"]
    run_owner(agent, command.replace("{version}", version))


@given(parsers.parse('the owner files the call "{call_id}" lasting {seconds:d} seconds with the transcript:'))
def _owner_files_call(agent: Agent, call_id: str, seconds: int, docstring: str) -> None:
    """A call conversation with its transcript attached, made through the CLI's `entity create`."""
    fields = {"started_at": _started_at(call_id), "medium": "call", "duration_sec": seconds}
    run_owner(
        agent,
        "a2kay entity create --type conversation --title Call --id "
        f"{call_id} --fields {shlex.quote(json.dumps(fields))} --body Minutes. --transcript {shlex.quote(docstring)}",
    )
    assert agent.output is not None
    assert agent.output[2] == 0, agent.output


def _started_at(call_id: str) -> str:
    """``2026-10-06_10-00-00Z`` as the instant ``2026-10-06T10:00:00Z``."""
    day, clock = call_id.split("_")
    return f"{day}T{clock.replace('-', ':')}"


_KIND_FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "kinds_at_format_12"


@given(parsers.parse('the vault holds ".a2kay/ontology/{name}.yml" as a2kay shipped it at format 12'))
def _vault_holds_old_kind(agent: Agent, name: str) -> None:
    """The kind file as it stood when format 12 was current (a vault migrated then holds this copy), written over the vault's."""
    target = place_path(agent, "vault", f".a2kay/ontology/{name}.yml")
    target.write_text((_KIND_FIXTURES / f"{name}.yml").read_text(encoding="utf-8"), encoding="utf-8")


_LFS_POINTER = "version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {size}\n"


@given(
    parsers.re(
        r"the "
        + _PLACE
        + r' file "(?P<path>[^"]+)" is (?P<state>deleted|corrupted|truncated|over the size cap|still being written|a git-lfs pointer)'
    )
)
@when(
    parsers.re(
        r"the "
        + _PLACE
        + r' file "(?P<path>[^"]+)" is (?P<state>deleted|corrupted|truncated|over the size cap|still being written|a git-lfs pointer)'
    )
)
def _file_state(agent: Agent, place: str, path: str, state: str) -> None:
    from a2kay.vaultfiles.attachments import _MAX_ATTACHMENT_BYTES  # noqa: PLC0415 — the cap the sweep applies

    target = place_path(agent, place, path)
    if state == "deleted":
        target.unlink()
    elif state == "corrupted":
        target.write_bytes(b"this is not a database\n" * 64)
    elif state == "truncated":
        # A real database cut short (a full disk, a copy that stopped): the header is good, the pages are not all there.
        for leftover in target.parent.glob(f"{target.name}-*"):
            leftover.unlink()
        target.write_bytes(target.read_bytes()[: max(4096, target.stat().st_size // 3)])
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


@given("the config home is deleted")
@when("the config home is deleted")
def _config_home_deleted(agent: Agent) -> None:
    # What a lost volume leaves: the folder is there, empty. The server that held it stops first, as it would.
    agent.stop()
    root = place_root(agent, "config home")
    for entry in root.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def _vault_tree(agent: Agent) -> dict[str, str]:
    """Every vault file's content hash, and the commit the vault stands on."""
    tree = {
        str(path.relative_to(agent.vault)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(agent.vault.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(agent.vault).parts
    }
    tree["HEAD"] = git(agent.vault, "rev-parse", "HEAD").strip()
    return tree


@given("the vault's files and commit are noted")
@when("the vault's files and commit are noted")
def _note_vault(agent: Agent) -> None:
    agent.extra["noted vault"] = _vault_tree(agent)


@then("the vault's files and commit are as they were noted")
def _vault_as_noted(agent: Agent) -> None:
    assert _vault_tree(agent) == agent.extra["noted vault"]


@given("the vault is copied aside")
@when("the vault is copied aside")
def _copy_aside(agent: Agent) -> None:
    # A backup of the whole vault folder, its git history included, as a volume snapshot has it.
    shutil.copytree(agent.vault, agent.root / "vault-copy", symlinks=True)


@when(parsers.re(r"the vault(?P<files>'s files, not its git history,)? (?:is|are) replaced by the copy made aside"))
def _replace_vault(agent: Agent, files: str | None) -> None:
    # The server is stopped first; the config home (the indexes) is left as it is: newer than the copy.
    agent.stop()
    # The folder itself stays (the owner's commands run in it): what is in it is swapped.
    for entry in agent.vault.iterdir():
        if entry.name == ".git" and files:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    shutil.copytree(
        agent.root / "vault-copy",
        agent.vault,
        symlinks=True,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".git") if files else None,
    )


# --- what the owner sees ----------------------------------------------------------------


@then(parsers.re(r"the " + _PLACE + r' (?P<holds>holds no|holds) "(?P<glob>[^"]+)"'))
def _holds(agent: Agent, place: str, holds: str, glob: str) -> None:
    root = place_root(agent, place)
    found = [p for p in root.glob(glob) if ".git" not in p.relative_to(root).parts]
    assert bool(found) == (holds == "holds"), f"the {place} {holds} {glob!r}: {found}"


def output_json(agent: Agent) -> object:
    assert agent.output is not None, "the owner ran nothing"
    try:
        return untsv(json.loads(agent.output[0]))
    except json.JSONDecodeError as exc:
        msg = f"the output is not JSON: {agent.output}"
        raise AssertionError(msg) from exc


@given(parsers.parse('the graph index still holds "{key}" as a name of "{ref}"'))
def _graph_holds_stale_key(agent: Agent, key: str, ref: str) -> None:
    # What a build older than the current key rule left: a row the unchanged file never rewrites. The server stops first.
    import sqlite3  # noqa: PLC0415 — only this step opens the index by hand

    agent.stop()
    graph = Path(os.environ["A2KAY_CONFIG_HOME"]) / "a2kay" / "default" / "graph.sqlite"
    with contextlib.closing(sqlite3.connect(graph)) as db, db:
        db.execute("INSERT INTO node_key (node_uri, key, fold) VALUES (?, ?, ?)", [f"kay://entity/{ref}", key, key.casefold()])


@given(parsers.parse('the owner splits "{ref}" into parts:'))
@when(parsers.parse('the owner splits "{ref}" into parts:'))
def _owner_splits(agent: Agent, ref: str, docstring: str) -> None:
    """The split verb is the owner's (CLI and API, never MCP): it takes the version the conversation reads at now."""
    version = dig(agent.ok("read", {"ref": ref}, actor="the owner"), "meta", "version")
    run_owner(agent, f"a2kay entity split --ref {ref} --version {version} --parts {shlex.quote(json.dumps(json.loads(docstring)))}")

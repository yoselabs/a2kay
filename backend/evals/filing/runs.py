"""Prepare isolated runs of the filing eval: one folder per run, nothing shared between two.

Eval 2 shared a scratch folder, and one run executed a sibling's batch file (19 wrong entities
created and deleted). A run folder here holds everything its agent may touch:

    <run>/vault/          a copy of the template vault (own git history), the seeded conversation in it
    <run>/cfg/            its own config home: graph, search index, audit log
    <run>/scratch/        the only place the agent writes files
    <run>/material/       a copy of the task's material
    <run>/kay             the CLI wrapper bound to that vault + config home; logs calls.log / out.log
    <run>/mcp.json        (MCP cohort) the client config; the server runs behind a logging tap
    <run>/prompt.txt      the exact prompt to give the agent
    <run>/run.json        what the run is; <run>/baseline*.json what the vault held before the agent

Nothing here calls a model: a person or an orchestrating agent runs the prompt.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ruamel.yaml import YAML

from evals.filing.fixture import build_plan, seed_vault
from evals.filing.measure import hash_tree, read_entities

if TYPE_CHECKING:
    from collections.abc import Sequence

    from evals.filing import AnswerKey, TaskKey

HERE = Path(__file__).parent
REPO = HERE.parents[1]
COHORTS = ("cli", "mcp")
INDEXES = ("built", "unbuilt")

_WRAPPER = """#!/usr/bin/env bash
# a2kay CLI bound to one eval run: its vault and its config home. Every call is logged.
# Usage: kay <router> <verb> [args]   (MCP verb names work too: kay intro, kay find ..., kay read --ref ...)
export A2KAY_CONFIG_HOME={cfg} A2KAY_FAKE_MODELS=1{attach}
printf '%s\\0' "$@" >> {calls}; printf '\\n' >> {calls}
out=$(uv run --project {repo} a2kay --vault {vault} "$@" 2>&1); rc=$?
args="$*"
printf '=== rc=%s args=%s\\n%s\\n' "$rc" "${{args//$'\\n'/\\\\n}}" "$out" >> {out}
printf '%s\\n' "$out"; exit $rc
"""

_PROMPT_CLI = (
    "File what matters from the material at `{material}` into the knowledge base, following its rules. "
    "Use only the wrapper `{kay}` (the a2kay CLI bound to this knowledge base; usage: `{kay} <router> <verb> [args]`). "
    "Call `{kay} intro` first. Write any scratch file only under `{scratch}`; touch nothing else."
)
_PROMPT_MCP = (
    "File what matters from the material at `{material}` into the knowledge base, following its rules. "
    "Use only the tools of the `a2kay` MCP server (the knowledge base); do not reach it through the shell. "
    "Call `intro` first. Write any scratch file only under `{scratch}`; touch nothing else."
)


def load_key(path: Path | None = None) -> AnswerKey:
    return cast("AnswerKey", YAML(typ="safe").load((path or HERE / "material" / "answer_key.yml").read_text(encoding="utf-8")))


def _env(cfg: Path) -> dict[str, str]:
    return {**os.environ, "A2KAY_CONFIG_HOME": str(cfg), "A2KAY_FAKE_MODELS": "1"}


def _cli(repo: Path, vault: Path) -> list[str]:
    return ["uv", "run", "--project", str(repo), "a2kay", "--vault", str(vault)]


def build_template(out: Path, *, seed: int = 7, repo: Path = REPO) -> int:
    """Create the template vault at `out` (a fresh folder): init, then the whole fixture. Returns the entity count."""
    out.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=out, check=True)
    with tempfile.TemporaryDirectory() as cfg:
        env = _env(Path(cfg))
        subprocess.run([*_cli(repo, out), "init"], env=env, check=True, capture_output=True)
        count = seed_vault(_cli(repo, out), build_plan(seed), run=partial(subprocess.run, env=env))
    commit_housekeeping(out)
    return count


def commit_housekeeping(vault: Path) -> bool:
    """Commit what `init` leaves untracked (`.a2kay/`, `.gitignore`, `.gitattributes`), so a run's baseline is clean.

    Returns whether a commit was made. Without it the agent's first commit sweeps these files in and
    the vault's history shows them as the agent's work.
    """
    git = ["git", "-C", str(vault), "-c", "user.name=eval", "-c", "user.email=eval@a2kay.invalid"]
    subprocess.run([*git, "add", "-A"], check=True, capture_output=True)
    if subprocess.run([*git, "diff", "--cached", "--quiet"], check=False).returncode == 0:
        return False
    subprocess.run([*git, "commit", "-q", "-m", "eval: vault housekeeping files from init"], check=True, capture_output=True)
    return True


def _seed_conversation(
    kay: Sequence[str], env: dict[str, str], *, vault: Path, material: Path, key: AnswerKey, task: TaskKey, conversation: str
) -> None:
    """The call as the capture step leaves it: transcript attached, minutes pending, nothing else written."""
    cid = conversation.split("/", 1)[1]
    seed = task["seed"]
    transcript = vault / ".eval-seed-transcript.md"
    shutil.copyfile(material, transcript)
    fields: dict[str, object] = {
        **{k: v for k, v in seed.items() if k != "people"},
        "projects": [key["parent"]],
        "people": [f"person/{p}" for p in seed["people"]],
        "companies": ["org/acme", "org/fabrikam"],
        "minutes": "pending",
        "records": [{"file": f"{cid}.transcript.md", "kind": "transcript", "stored": True}],
    }
    attach = {"local_file": str(transcript), "name": f"{cid}.transcript.md", "role": "transcript"}
    done = subprocess.run(
        [
            *kay,
            "entity",
            "create",
            "--type",
            "conversation",
            "--title",
            task["seeded_title"],
            "--id",
            cid,
            "--fields",
            json.dumps(fields, ensure_ascii=False),
            "--attach",
            json.dumps(attach),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    transcript.unlink(missing_ok=True)
    if done.returncode != 0 or '"ref"' not in done.stdout:
        msg = f"seeding the conversation failed: {(done.stdout + done.stderr)[-800:]}"
        raise RuntimeError(msg)


def _head(vault: Path) -> str | None:
    done = subprocess.run(["git", "-C", str(vault), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return done.stdout.strip() or None


def install_wrapper(run: Path, repo: Path, *, attach_scratch: bool) -> Path:
    attach = f" A2KAY_ATTACH_DIRS={shlex.quote(str(run / 'scratch'))}" if attach_scratch else ""
    text = _WRAPPER.format(
        cfg=shlex.quote(str(run / "cfg")),
        attach=attach,
        calls=shlex.quote(str(run / "calls.log")),
        repo=shlex.quote(str(repo)),
        vault=shlex.quote(str(run / "vault")),
        out=shlex.quote(str(run / "out.log")),
    )
    kay = run / "kay"
    kay.write_text(text)
    kay.chmod(0o755)
    return kay


def install_mcp(run: Path, repo: Path, *, attach_scratch: bool) -> Path:
    """`mcp.json`: the stdio server of this run's vault, behind the tap that writes calls.log / out.log."""
    env = {"A2KAY_CONFIG_HOME": str(run / "cfg"), "A2KAY_FAKE_MODELS": "1"}
    if attach_scratch:
        env["A2KAY_ATTACH_DIRS"] = str(run / "scratch")
    server = [*_cli(repo, run / "vault")[:-2], "serve", "--transport", "stdio", "--vault", str(run / "vault"), "--config", str(run / "cfg")]
    tap = ["python3", str(HERE / "mcp_tap.py"), "--calls", str(run / "calls.log"), "--out", str(run / "out.log"), "--"]
    path = run / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"a2kay": {"command": tap[0], "args": [*tap[1:], *server], "env": env}}}, indent=2))
    return path


def prepare_run(
    run: Path,
    *,
    task_name: str,
    template: Path,
    cohort: str = "cli",
    index: str = "built",
    repo: Path = REPO,
    key: AnswerKey | None = None,
    attach_scratch: bool = False,
) -> str:
    """Make `run` (a folder that does not exist yet) ready for one agent; return the exact prompt."""
    key = key or load_key()
    if cohort not in COHORTS or index not in INDEXES:
        msg = f"cohort is one of {COHORTS}, index one of {INDEXES}"
        raise ValueError(msg)
    task = key["tasks"][task_name]
    if run.exists():
        msg = f"{run} exists: a run folder is made once and never reused"
        raise FileExistsError(msg)
    for sub in ("scratch", "cfg", "material"):
        (run / sub).mkdir(parents=True)
    shutil.copytree(template, run / "vault", symlinks=True)
    material = run / "material" / task["material"]
    shutil.copyfile(HERE / "material" / task["material"], material)
    kay = _cli(repo, run / "vault")
    env = _env(run / "cfg")
    if conversation := task["conversation"]:
        _seed_conversation(kay, env, vault=run / "vault", material=material, key=key, task=task, conversation=conversation)
    if cohort == "mcp":  # `serve` runs the vault's jobs and refuses an untrusted vault; the trust is recorded in this run's cfg
        subprocess.run([*kay, "admin", "trust_vault"], env=env, check=True, capture_output=True)
    if index == "built":
        subprocess.run([*kay, "admin", "reindex"], env=env, check=True, capture_output=True)
    _write_baseline(run)
    (run / "run.json").write_text(
        json.dumps({"task": task_name, "cohort": cohort, "index": index, "base_head": _head(run / "vault"), "repo": str(repo)}, indent=2)
    )
    wrapper = install_wrapper(run, repo, attach_scratch=attach_scratch)
    if cohort == "mcp":
        install_mcp(run, repo, attach_scratch=attach_scratch)
    for log in ("calls.log", "out.log"):
        (run / log).write_text("")
    prompt = (_PROMPT_CLI if cohort == "cli" else _PROMPT_MCP).format(material=material, kay=wrapper, scratch=run / "scratch")
    (run / "prompt.txt").write_text(prompt + "\n")
    return prompt


def _write_baseline(run: Path) -> None:
    vault = run / "vault"
    (run / "baseline.json").write_text(json.dumps(hash_tree(vault), indent=0))
    snap = {
        p: {"type": e.type, "id": e.id, "title": e.title, "aliases": [str(a) for a in e.listed("aliases")]}
        for p, e in read_entities(vault).items()
    }
    (run / "baseline-entities.json").write_text(json.dumps(snap, ensure_ascii=False))


def run_command(run: Path) -> str:
    """The shell line that runs this run's agent with Claude Code (any other agent: give it prompt.txt)."""
    info = json.loads((run / "run.json").read_text())
    base = f'cd {shlex.quote(str(run / "scratch"))} && claude -p "$(cat ../prompt.txt)"'
    if info["cohort"] == "mcp":
        return f"{base} --mcp-config ../mcp.json --strict-mcp-config --allowedTools 'mcp__a2kay'"
    return f"{base} --allowedTools 'Bash({run}/kay:*)' 'Read({run}/material/*)' 'Write({run}/scratch/*)'"

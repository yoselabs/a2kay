"""CLI routing: `main()` dispatches on the first non-flag token.

a2kay's own subcommands — `serve` (FastMCP listener + co-resident loopback-TCP spoke,
Phase 4-5) and the owner-bridge helpers `token` / `status` (no a2kit, no DuckDB) — are
handled natively; every other command falls through to the a2kit App path (CLI is
Phase 6). These pin the `_subcommand` predicate that makes that split.
"""

from __future__ import annotations

import inspect
import re

import pytest

from a2kay.__main__ import _subcommand
from a2kay.app import ROUTER_TYPES
from a2kay.verb_derivation import derive_cli_verbs
from tests._cli import run_cli


def test_native_subcommands_are_detected() -> None:
    assert _subcommand(["serve"]) == "serve"
    assert _subcommand(["serve", "--transport", "http", "--port", "9000"]) == "serve"
    assert _subcommand(["token"]) == "token"
    assert _subcommand(["status", "--port", "8000"]) == "status"


def test_flags_are_skipped_to_find_the_subcommand() -> None:
    assert _subcommand(["serve", "--host", "127.0.0.1"]) == "serve"
    assert _subcommand(["--transport=http", "serve"]) == "serve"


def test_non_native_commands_fall_through() -> None:
    assert _subcommand([]) is None
    assert _subcommand(["entity", "read"]) == "entity"  # a real subcommand, just not native
    assert _subcommand(["--help"]) is None


# --- --help is how an agent discovers the CLI: every command answers it (a2kay-f971) ---

_GLOBAL_OPTIONS = ("--vault", "--config", "--instance", "--json")
_OWN_COMMANDS = ("init", "migrate", "serve", "token", "bridge", "snippet", "status", "owner-login-item")
_SHORTCUTS = ("sync", "doctor")
_OWN_SUBCOMMANDS = ("admin reid",)  # run before the verb parser, under a router name
_VERBS = [(router.slug, leaf) for router in ROUTER_TYPES for leaf, _ in derive_cli_verbs(router)]


def _described(text: str) -> bool:
    """True when the help has prose between its usage block and its argument list."""
    blocks = text.split("\n\n")
    return len(blocks) > 2 and not blocks[1].startswith(("options:", "positional arguments:"))


def _bare_arguments(text: str) -> list[str]:
    """The options and positionals listed with no help text beside or under them."""
    bare: list[str] = []
    lines = text.splitlines()
    in_arguments = False
    for at, line in enumerate(lines):
        if line in {"options:", "positional arguments:"}:
            in_arguments = True
        elif not line.startswith(" "):
            in_arguments = False
        elif in_arguments and (found := re.match(r"^ {2,4}(\S.*?)(?: {2,}\S.*)?$", line)) and "  " not in line.strip():
            following = lines[at + 1] if at + 1 < len(lines) else ""
            if not re.match(r"^ {8,}\S", following):
                bare.append(found.group(1))
    return bare


def test_top_level_help_names_every_command_and_global_option() -> None:
    run = run_cli("--help")
    assert run.returncode == 0
    for command in (*_OWN_COMMANDS, *_SHORTCUTS, *_OWN_SUBCOMMANDS, *(router.slug for router in ROUTER_TYPES)):
        assert re.search(rf"^ +{re.escape(command)} ", run.stdout, re.MULTILINE), command
    for option in _GLOBAL_OPTIONS:
        assert option in run.stdout
    assert _bare_arguments(run.stdout) == []


@pytest.mark.parametrize("command", _OWN_COMMANDS)
def test_each_own_command_describes_itself_and_every_option(command: str) -> None:
    run = run_cli(command, "--help")
    assert run.returncode == 0
    assert _described(run.stdout), run.stdout
    assert _bare_arguments(run.stdout) == []


@pytest.mark.parametrize("router", ROUTER_TYPES, ids=lambda router: router.slug)
def test_each_router_describes_itself_and_lists_its_verbs(router: type) -> None:
    run = run_cli(router.slug, "--help")
    assert run.returncode == 0
    assert _described(run.stdout), run.stdout
    for leaf, _ in derive_cli_verbs(router):
        assert re.search(rf"^ +{leaf}(?: +|\n +)\S", run.stdout, re.MULTILINE), leaf


@pytest.mark.parametrize(("slug", "leaf"), _VERBS, ids=[f"{slug}-{leaf}" for slug, leaf in _VERBS])
def test_each_verb_prints_the_description_an_agent_reads_over_mcp(slug: str, leaf: str) -> None:
    router = next(r for r in ROUTER_TYPES if r.slug == slug)
    doc = inspect.getdoc(getattr(router, leaf)) or ""
    run = run_cli(slug, leaf, "--help")
    assert run.returncode == 0
    assert doc, f"{slug} {leaf} has no docstring"
    assert doc in run.stdout


@pytest.mark.parametrize("shortcut", _SHORTCUTS)
def test_each_shortcut_prints_the_help_of_the_verb_it_runs(shortcut: str) -> None:
    run = run_cli(shortcut, "--help")
    assert run.returncode == 0
    assert _described(run.stdout), run.stdout

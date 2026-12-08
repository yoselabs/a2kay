"""The hook behind the vault's deny rules: it tells an agent which MCP verb to use (a2kay-mwpr, ADR 0046 section 2).

Claude Code deny rules carry no custom message, so a refused read of ``Vault/`` is a bare denial. A PreToolUse hook can
refuse with a reason, and this one does: a file tool aimed at the vault, or a shell command that names its path, is
refused with the verb that does the job. It only compares paths; it reads nothing from the vault and runs nothing in it.
Anything it cannot read or does not recognise passes: the deny rules and the sandbox remain the enforcement.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Final

#: The tools the hook watches, with the path argument each takes.
_PATH_ARG: Final = {"Read": "file_path", "Edit": "file_path", "Write": "file_path", "NotebookEdit": "notebook_path"}
#: The hook's ``matcher``: the tools above and the shell.
MATCHER: Final = "|".join((*_PATH_ARG, "Bash"))
_VERB: Final = {"Read": "read", "Edit": "update", "Write": "update", "NotebookEdit": "update", "Bash": "find"}


#: ``NAME=value`` words that may precede a command.
_ENV_WORDS = re.compile(r"""(?:[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|"[^"]*"|[^\s'"]*)\s+)*""")
#: What chains, redirects or substitutes: a command with any of them is not one a2kay command.
_SHELL_SYNTAX = re.compile(r"[;&|<>`$()\n\r]")


def _is_a2kay_command(command: str) -> bool:
    """Whether ``command`` is one plain ``a2kay`` invocation (env words first, no chaining or substitution).
    a2kay reads the vault itself and answers through its verbs, so naming the vault in its arguments (``--vault``,
    ``A2KAY_VAULT=``) reaches nothing the guard protects. ``$VAR`` is refused too, which can name any file."""
    if _SHELL_SYNTAX.search(command) is not None:
        return False
    words = _ENV_WORDS.sub("", command.strip(), count=1).split(None, 1)
    return bool(words) and Path(words[0]).name == "a2kay"


def _inside(raw: str, vault: Path, cwd: str) -> bool:
    where = os.path.normpath(Path(cwd, raw))
    base = os.path.normpath(vault)
    return where == base or where.startswith(base + os.sep)


def decide(payload: dict[str, object], vault: Path) -> str | None:
    """The reason to refuse this tool call, or ``None`` when it does not touch the vault."""
    tool = payload.get("tool_name")
    args = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(args, dict):
        return None
    given = payload.get("cwd")
    cwd = given if isinstance(given, str) else str(vault.parent)
    if tool in _PATH_ARG:
        raw = args.get(_PATH_ARG[tool])
        hit = isinstance(raw, str) and _inside(raw, vault, cwd)
    elif tool == "Bash":
        command = args.get("command")
        hit = isinstance(command, str) and str(vault) in command and not _is_a2kay_command(command)
    else:
        return None
    if not hit:
        return None
    verb = _VERB[tool]
    return (
        f"The vault's files are reached only through the a2kay MCP server, never directly. Use the `{verb}` verb"
        " (`read` opens a note, `find` searches, `update` changes one; `intro` says where to start)."
    )


def run(stdin_text: str, vault: Path) -> int:
    """Hook entry: read the call from ``stdin_text``; print a deny decision when it aims at the vault. Always exit 0."""
    try:
        payload = json.loads(stdin_text)
    except json.JSONDecodeError:
        return 0
    reason = decide(payload, vault) if isinstance(payload, dict) else None
    if reason is not None:
        decision = {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}
        sys.stdout.write(json.dumps({"hookSpecificOutput": decision}) + "\n")
    return 0


__all__ = ["MATCHER", "decide", "run"]

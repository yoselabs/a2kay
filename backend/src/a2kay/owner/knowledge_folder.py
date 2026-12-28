"""The knowledge folder — the one folder an agent session opens (ADR 0046 §1).

```
Knowledge/
  AGENTS.md, CLAUDE.md   a2kay writes only its managed region
  .mcp.json              the a2kay server: the local one, or a remote address
  .claude/settings.json  denies agents the files of Vault/ (file tools and shell); absent without a Vault/
  Vault/                 the vault; MCP only for agents (absent against a remote server)
  Import/                put files here
```

Everything here is generated per machine and safe to repeat: a file the owner wrote is
kept (the managed region is replaced between its markers, other `.mcp.json` servers stay),
and an `a2kay` server entry the owner already has is not rewritten. Nothing is committed
into the vault. "MCP only" is enforced here (a2kay-fmj1.2) by deny rules and sandbox limits; Claude Code
deny rules carry no custom message, so a PreToolUse hook (`a2kay vault-guard`) refuses first and names the MCP verb.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
from typing import TYPE_CHECKING, cast

import git_porcelain as git
from managed_region import replace_region

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.vault_config import read_vault_config
from a2kay.owner.attach_recipe import server_name
from a2kay.owner.vault_guard import MATCHER

if TYPE_CHECKING:
    from pathlib import Path

_START = "<!-- >>> a2kay (managed: edits between these markers are replaced) >>> -->"
_END = "<!-- <<< a2kay <<< -->"

#: What an agent opening the folder is told; the rule itself lives in the vault (ADR 0046 §2).
_REGION = """\
## Knowledge folder

- `Vault/` is the knowledge base. Reach it only through the a2kay MCP server, reads included; never open its files directly.
  Start with `intro`. A note worth finding later goes in the vault, under its project, else in the day's journal.
- `Import/` is the hand-over queue: files the owner puts there are taken into the vault and moved to `Import/Imported/`
  (a refused one to `Import/Failed/`, with the reason). Do not edit or delete in it.
- Working files that are not knowledge (data, scratch, repros, builds) live in `~/Workspaces/<project>`, never here.
"""


class KnowledgeFolderError(Exception):
    """The folder cannot be set up as asked (a clone that failed, a malformed `.mcp.json`)."""


def _write_region(path: Path) -> str:
    """Put the managed region in ``path``, keeping the owner's text around it."""
    before = path.read_text(encoding="utf-8") if path.exists() else None
    after = replace_region(before or "", _REGION, start_marker=_START, end_marker=_END)
    if after == before:
        return "kept"
    path.write_text(after, encoding="utf-8")
    return "created" if before is None else "updated"


def _claude_md(root: Path) -> str:
    """CLAUDE.md is AGENTS.md (a link); a CLAUDE.md the owner already has gets the region itself."""
    link = root / "CLAUDE.md"
    if link.is_symlink() or not link.exists():
        if link.is_symlink() and link.resolve() == (root / "AGENTS.md").resolve():
            return "kept"
        if not link.exists():
            link.symlink_to("AGENTS.md")
            return "created"
    return _write_region(link)


def _load_json_object(path: Path) -> dict[str, object]:
    try:
        return cast("dict[str, object]", json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}
    except json.JSONDecodeError as exc:
        msg = f"{path} is not valid JSON ({exc.msg}); fix or remove it, then run this again"
        raise KnowledgeFolderError(msg) from exc


def _section(parent: dict[str, object], key: str) -> dict[str, object]:
    """``parent[key]`` as the settings object it is, made when it is missing."""
    return cast("dict[str, object]", parent.setdefault(key, {}))


def _listed(parent: dict[str, object], key: str) -> list[str]:
    """``parent[key]`` as the list of strings it is, made when it is missing."""
    return cast("list[str]", parent.setdefault(key, []))


def _mcp_json(root: Path, *, entry: dict[str, object], key: str) -> str:
    """Add the server ``key`` to ``.mcp.json``; every other server, and an existing ``key``, is left alone."""
    path = root / ".mcp.json"
    doc = _load_json_object(path)
    servers = _section(doc, "mcpServers")
    if key in servers:
        return "kept"
    servers[key] = entry
    existed = path.exists()
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return "updated" if existed else "created"


def _guard(path: Path, vault: Path, *, enable_sandbox: bool) -> str:
    """Merge the vault's deny rules and sandbox limits into the Claude Code settings at ``path``.

    Claude Code: a ``Read`` deny also blocks Edit and Write on the path (``Edit`` is added for NotebookEdit);
    ``//path`` is an absolute path in a permission rule; ``sandbox.filesystem.denyRead/denyWrite`` hold at the OS
    level for every shell command once the sandbox is on. ``enable_sandbox`` turns it on only where the file has not
    said otherwise: the knowledge folder's own settings do, the user's never do (it would sandbox every project).
    Everything else in the file, and what is already listed, stays."""
    doc = _load_json_object(path)
    before = json.dumps(doc, sort_keys=True)
    deny = _listed(_section(doc, "permissions"), "deny")
    for rule in (f"Read(/{vault}/**)", f"Edit(/{vault}/**)"):
        if rule not in deny:
            deny.append(rule)
    sandbox = _section(doc, "sandbox")
    for key in ("denyRead", "denyWrite"):
        listed = _listed(_section(sandbox, "filesystem"), key)
        if str(vault) not in listed:
            listed.append(str(vault))
    if enable_sandbox:
        sandbox.setdefault("enabled", True)
    _hook(doc, vault)
    if json.dumps(doc, sort_keys=True) == before:
        return "kept"
    existed = path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return "updated" if existed else "created"


def _mcp_only(vault: Path) -> bool:
    """Whether the vault's own config says agents reach it only through MCP (ADR 0046 section 2)."""
    try:
        return read_vault_config(vault).mcp_only
    except InvalidArgumentError as exc:
        msg = f"{vault}/.a2kay/config.yml: {exc}"
        raise KnowledgeFolderError(msg) from exc


def _hook(doc: dict[str, object], vault: Path) -> None:
    """Add the vault-guard PreToolUse hook to the settings ``doc``; the owner's own hooks, and a hook already there, stay."""
    command = f"{shutil.which('a2kay') or 'a2kay'} vault-guard {shlex.quote(str(vault))}"
    entries = cast("list[dict[str, object]]", _section(doc, "hooks").setdefault("PreToolUse", []))
    if any(h.get("command") == command for e in entries for h in cast("list[dict[str, object]]", e.get("hooks", []))):
        return
    entries.append({"matcher": MATCHER, "hooks": [{"type": "command", "command": command}]})


def _vault(root: Path, *, clone: str | None) -> str:
    """Make ``Vault/``; with ``clone``, fill it from that repository when it is still empty."""
    vault = root / "Vault"
    created = not vault.exists()
    vault.mkdir(exist_ok=True)
    if clone is not None and not any(vault.iterdir()):
        try:
            git.run_git(root, "clone", clone, vault.name, ambient=os.environ)
        except git.GitError as exc:
            if created:
                vault.rmdir()
            msg = f"could not clone {clone} into {vault}: {exc}"
            raise KnowledgeFolderError(msg) from exc
        return "cloned"
    return "created" if created else "kept"


def set_up(
    root: Path,
    *,
    instance: str,
    url: str,
    remote: bool,
    clone: str | None = None,
    user_settings: Path | None = None,
) -> list[str]:
    """Create or refresh the knowledge folder at ``root``; one ``"<what>: <state>"`` line per piece.

    ``remote`` means the vault lives behind ``url`` (no ``Vault/`` here); otherwise ``Vault/`` is made,
    and filled from ``clone`` (a second machine) when given. ``user_settings`` (Claude Code's
    ``~/.claude/settings.json``) also gets the vault's deny rules, for sessions opened outside this folder.
    """
    lines: list[str] = []
    if user_settings is not None and remote:
        msg = "--user-settings guards a vault on this machine, and a remote server's folder has none"
        raise KnowledgeFolderError(msg)
    for path in (root / ".mcp.json", root / ".claude" / "settings.json", *([user_settings] if user_settings else [])):
        _load_json_object(path)  # the inputs that can fail: before anything is written
    if not remote and (root / "Vault").is_dir():
        _mcp_only(root / "Vault")  # a vault config that cannot be read stops the setup before it writes
    root.mkdir(parents=True, exist_ok=True)
    if not remote:
        lines.append(f"Vault/: {_vault(root, clone=clone)}")
    import_dir = root / "Import"
    lines.append(f"Import/: {'kept' if import_dir.exists() else 'created'}")
    import_dir.mkdir(exist_ok=True)
    lines.append(f"AGENTS.md: {_write_region(root / 'AGENTS.md')}")
    lines.append(f"CLAUDE.md: {_claude_md(root)}")
    entry: dict[str, object] = {"type": "http", "url": url}
    lines.append(f".mcp.json: {_mcp_json(root, entry=entry, key=server_name(instance))}")
    if not remote:
        vault = (root / "Vault").absolute()
        if _mcp_only(vault):
            lines.append(f".claude/settings.json: {_guard(root / '.claude' / 'settings.json', vault, enable_sandbox=True)}")
            if user_settings is not None:
                lines.append(f"{user_settings}: {_guard(user_settings, vault, enable_sandbox=False)}")
        else:
            lines.append(".claude/settings.json: not guarded (the vault's config.yml lets agents open its files: agent_access)")
    return lines


__all__ = ["KnowledgeFolderError", "set_up"]

"""The vault-side own commands: init, admin reid, vault-guard, knowledge."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING, cast

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import (
    NotAVaultError,
    OwnerConflictError,
    StorageModeError,
)

if TYPE_CHECKING:
    from pathlib import Path

from a2kay.cli.commands import ADMIN_REID_HELP, OWN_COMMANDS, own_args


def run_init(argv: list[str]) -> None:
    """Make the folder a vault (the only command that creates one; init-only-vaults D1-D3, D7).

    Writes ``.a2kay/`` and the selected plugin, the ``.gitignore`` managed region and
    ``.gitattributes``; safe to run again. Runs no git command. Usage:
    ``a2kay init [--plugin kernel|none] [--vault PATH]``. An older vault is brought up to date by
    ``a2kay migrate``, not by init.
    """
    from pathlib import Path  # noqa: PLC0415

    import git_porcelain as git  # noqa: PLC0415

    from a2kay.app import init_vault  # noqa: PLC0415
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay init", description=OWN_COMMANDS["init"])
    parser.add_argument("--plugin", action="append", default=None, help="plugin for a new vault: kernel (default) or none; repeatable")
    parser.add_argument(
        "--vault", type=Path, default=None, help="the folder to make a vault (default: $A2KAY_VAULT, else the current folder)"
    )
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(own_args(argv, "init"))
    existed = VaultLayout.resolve(args.instance, args.vault, args.config).is_vault()
    try:
        layout = init_vault(
            args.instance,
            vault_root=args.vault,
            config_root=args.config,
            plugin=args.plugin,
        )
    except StorageModeError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"a2kay: {'updated' if existed else 'created'} the knowledge base at {layout.vault_root}")
    if not git.is_repo(layout.vault_root):
        print("a2kay: not a git repository yet — history needs one: run `git init` there")


def run_admin_reid(argv: list[str]) -> None:
    """Rename entity ids in the vault and rewrite every reference to them (offline owner tool).

    ``a2kay admin reid OLD NEW`` or ``a2kay admin reid --map FILE`` (a JSON object of
    ``{"type/old": "type/new"}``). Stop the server first: this edits files directly, runs no
    version-control command, and takes the vault's owner lock. ``--dry-run`` prints the plan
    and writes nothing.
    """
    import json  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core.typed_errors import InvalidArgumentError  # noqa: PLC0415
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from a2kay.core.vault.owner_lock import OwnerLock  # noqa: PLC0415
    from a2kay.services.files.reid import apply_reid, plan_reid  # noqa: PLC0415
    from a2kay.services.ontology_store import OntologyStore  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay admin reid", description=ADMIN_REID_HELP)
    parser.add_argument("pair", nargs="*", help="OLD NEW: one rename, as type/id type/id")
    parser.add_argument("--map", type=Path, default=None, help='a JSON file of {"type/old": "type/new"} pairs, applied in one pass')
    parser.add_argument("--dry-run", action="store_true", help="print the plan (moves, rewrite counts per file); change nothing")
    parser.add_argument("--vault", type=Path, default=None, help="the vault (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--instance", default="default", help="the instance whose lock to take")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(own_args(own_args(argv, "admin"), "reid"))
    if len(args.pair) not in {0, 2} or (args.map is None) == (len(args.pair) == 0):
        parser.error("give one pair (OLD NEW) or --map FILE")
    pairs: dict[str, str] = {args.pair[0]: args.pair[1]} if args.pair else {}
    try:
        if args.map is not None:
            loaded: object = json.loads(Path(args.map).read_text(encoding="utf-8"))
            if not isinstance(loaded, dict) or not all(isinstance(v, str) for v in cast("dict[object, object]", loaded).values()):
                parser.error('--map must hold a JSON object of {"type/old": "type/new"}')
            pairs = {str(k): str(v) for k, v in cast("dict[object, object]", loaded).items()}
        layout = VaultLayout.resolve(args.instance, args.vault, args.config)
        if not layout.is_vault():
            msg = f"{layout.vault_root} is not an a2kay vault (run `a2kay init`)"
            raise NotAVaultError(msg)  # noqa: TRY301
        ontology = OntologyStore.for_layout(layout)
        ontology.load()
        lock = None if args.dry_run else OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root)
        try:
            plan = plan_reid(layout.vault_root, ontology.schemas, pairs)
            for line in plan.report():
                print(f"a2kay: {line}")
            if args.dry_run:
                print("a2kay: dry run: nothing was written")
            elif plan.changes_anything:
                apply_reid(layout.vault_root, plan, ontology.schemas)
                print("a2kay: done; run `a2kay admin reindex` before the server starts again")
            else:
                print("a2kay: nothing to rename")
        finally:
            if lock is not None:
                lock.release()
    except (InvalidArgumentError, NotAVaultError, OwnerConflictError, OSError, ValueError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def run_vault_guard(argv: list[str]) -> None:
    """The PreToolUse hook ``a2kay knowledge`` puts in the folder's settings. Usage: ``a2kay vault-guard VAULT``."""
    from pathlib import Path  # noqa: PLC0415

    from a2kay.owner.vault_guard import run  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay vault-guard", description=OWN_COMMANDS["vault-guard"])
    parser.add_argument("vault", type=Path, help="the vault folder whose files are refused")
    args = parser.parse_args(own_args(argv, "vault-guard"))
    raise SystemExit(run(sys.stdin.read(), args.vault))


def run_knowledge(argv: list[str]) -> None:
    """Create or refresh the knowledge folder (ADR 0046 §1). Usage: ``a2kay knowledge FOLDER``.

    ``--server URL`` points the folder at a remote server and leaves ``Vault/`` out;
    ``--clone URL`` fills ``Vault/`` from the vault's repository, on a second machine.
    Opens no store, so it is safe with a server up.
    """
    from pathlib import Path  # noqa: PLC0415

    from a2kay.owner.knowledge_folder import KnowledgeFolderError, set_up  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay knowledge", description=OWN_COMMANDS["knowledge"])
    parser.add_argument("folder", type=Path, help="the knowledge folder, e.g. ~/Knowledge")
    parser.add_argument("--server", default=None, help="a remote server's MCP address; the folder then has no Vault/")
    parser.add_argument("--clone", default=None, help="a git repository to clone into Vault/ when it is empty")
    parser.add_argument(
        "--user-settings",
        action="store_true",
        help="also add the vault's deny rules to ~/.claude/settings.json, so sessions opened outside the folder cannot read it either",
    )
    parser.add_argument("--host", default="127.0.0.1", help="the local server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the local server's port")
    parser.add_argument("--instance", default="default", help="the instance whose server name to use")
    args = parser.parse_args(own_args(argv, "knowledge"))
    if args.server is not None and args.clone is not None:
        print("a2kay: --clone fills Vault/, which a remote server's folder does not have", file=sys.stderr)
        raise SystemExit(1)
    if args.server is None:
        from a2kay.transport.endpoint import MCP_PATH  # noqa: PLC0415

        url = f"http://{args.host}:{args.port}{MCP_PATH}"
    else:
        url = args.server
    folder: Path = args.folder.expanduser()
    user_settings = Path.home() / ".claude" / "settings.json" if args.user_settings else None
    try:
        lines = set_up(
            folder,
            instance=args.instance,
            url=url,
            remote=args.server is not None,
            clone=args.clone,
            user_settings=user_settings,
        )
    except KnowledgeFolderError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"a2kay: knowledge folder {folder}")
    for line in lines:
        print(f"  {line}")
    if args.server is None and args.clone is None and not (folder / "Vault" / ".a2kay").exists():
        print(f"a2kay: Vault/ has no vault yet: run `a2kay init --vault {folder / 'Vault'}`")

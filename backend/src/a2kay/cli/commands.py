"""The commands a2kay runs before the verb parser, and the argument split they share."""

from __future__ import annotations

ADMIN_REID_HELP = "Rename entity ids and rewrite every reference to them (offline: stop the server first)."


STATUS_PROBE_TIMEOUT_S = 10.0


#: The commands a2kay runs before the verb parser, and what each does: their own ``--help``
#: says it first, and ``a2kay --help`` lists them all (a2kay-f971).
OWN_COMMANDS: dict[str, str] = {
    "init": "Make the folder a vault.",
    "migrate": "Bring an older vault's a2kay files up to date with this version.",
    "serve": "Serve the vault to MCP clients.",
    "bridge": "Relay MCP between stdio and the running server, for clients that only start programs.",
    "snippet": "Print the .mcp.json entry that attaches a client to the shared server.",
    "status": "Report whether the shared server is up, its version, and the vault history's state.",
    "health": "Print what the shared server waits for (its /healthz); exit 0 only when it is ready.",
    "models": "Pull the search models into the Hugging Face cache at their pinned revisions (`models pull`).",
    "knowledge": "Create or refresh the knowledge folder: Vault/, Import/, AGENTS.md, CLAUDE.md and .mcp.json (safe to repeat).",
    "vault-guard": "The hook that refuses a file tool aimed at the vault and names the MCP verb (reads a tool call on stdin).",
    "owner-login-item": "Install, remove, report, stop or start the macOS login item that keeps the server running.",
    "owner-update": "Fast-forward this checkout to origin/main, reinstall it, restart the login item (macOS) and check it.",
    "sync": "Same as `admin sync`: one history sync now, through a running server if any.",
    "doctor": "Same as `graph doctor`: lint every file with the write rules.",
    "admin reid": ADMIN_REID_HELP,
}


def own_args(argv: list[str], verb: str) -> list[str]:
    """``argv`` without its one ``verb`` token, wherever it sits (flags may come before it).

    Each owner verb parses the rest strictly (``parse_args``, ``--help`` kept): a flag it does
    not know is refused, never swallowed, since a swallowed ``--help`` runs the verb (a2kay-1k99).
    """
    at = argv.index(verb) if verb in argv else len(argv)
    return [*argv[:at], *argv[at + 1 :]]

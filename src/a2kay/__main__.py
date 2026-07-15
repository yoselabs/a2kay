"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import argparse
import sys

import a2kit

from a2kay.app import build_app
from a2kay.core.typed_errors import OwnerConflictError
from a2kay.serve import serve


def _routes_to_fastmcp_serve(argv: list[str]) -> bool:
    """True for a plain ``a2kay serve`` (public MCP listener) the FastMCP path owns.

    The sunset flips the **public** MCP listener to a2kay's own FastMCP serve
    (Phase 4). Two invocations still fall through to the a2kit App path:

    * any non-``serve`` command — the CLI is Phase 6;
    * ``serve --internal-uds …`` — the co-resident spoke's UDS transport is
      re-homed off a2kit in Phase 5, so until then a spoke serve stays on a2kit.

    The subcommand is the first non-flag token (a2kit exposes no global options
    before it); the spoke is detected by the ``--internal-uds`` flag anywhere in
    the serve args.
    """
    subcommand = next((tok for tok in argv if not tok.startswith("-")), None)
    if subcommand != "serve":
        return False
    return not any(tok == "--internal-uds" or tok.startswith("--internal-uds=") for tok in argv)


def _run_fastmcp_serve(argv: list[str]) -> None:
    """Parse the public ``serve`` flags and run a2kay's FastMCP server (blocking).

    Mirrors a2kit's ``serve`` option surface for the flags the public listener
    uses (``--transport`` / ``--host`` / ``--port``); a2kit-era flags the FastMCP
    path does not consume yet are tolerated and ignored. ``build_components``
    (inside ``serve``) opens the DuckDB sidecars eagerly, so an already-running
    session surfaces as :class:`OwnerConflictError` — refused cleanly on stderr,
    never an opaque ``-32000``.
    """
    parser = argparse.ArgumentParser(prog="a2kay serve", add_help=False)
    parser.add_argument("--transport", default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    # argv[0] is the "serve" token; parse the rest, ignoring unknown a2kit-era flags.
    args, _ignored = parser.parse_known_args([tok for tok in argv if tok != "serve"])
    try:
        serve(transport=args.transport, host=args.host, port=args.port)
    except OwnerConflictError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def main() -> None:
    """Run the a2kay CLI, or a2kay's own FastMCP server for a plain ``serve``.

    A plain ``a2kay serve`` is served by a2kay's FastMCP path (sunset Phase 4);
    every other command — and ``serve --internal-uds`` — runs the a2kit App path
    until the CLI (Phase 6) and spoke (Phase 5) migrate.

    ``build_app`` opens the DuckDB sidecars eagerly; if another process on this
    vault already holds the write lock, that surfaces as :class:`OwnerConflictError`.
    Until the local-owner bridge lands, only one session per vault is supported, so
    we refuse with a clear message on stderr and a non-zero exit — never an opaque
    ``-32000`` traceback. (stdout is the MCP protocol channel; diagnostics go to
    stderr.)
    """
    argv = sys.argv[1:]
    if _routes_to_fastmcp_serve(argv):
        _run_fastmcp_serve(argv)
        return

    try:
        app = build_app()
    except OwnerConflictError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    a2kit.run(app)


if __name__ == "__main__":
    main()

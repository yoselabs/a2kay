"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import argparse
import sys

import a2kit

from a2kay.app import build_app
from a2kay.core.typed_errors import OwnerConflictError
from a2kay.serve import serve


def _routes_to_fastmcp_serve(argv: list[str]) -> bool:
    """True for any ``a2kay serve`` — the FastMCP path owns serve outright.

    The sunset flipped the public MCP listener (Phase 4) and now the internal
    spoke too (Phase 5): a2kay's FastMCP ``serve`` co-resides its own
    UDS-over-FastMCP spoke, so ``serve --internal-uds`` no longer needs a2kit.
    Only non-``serve`` commands still fall through to the App path (CLI is Phase
    6). The subcommand is the first non-flag token (a2kit exposes no global
    options before it).
    """
    subcommand = next((tok for tok in argv if not tok.startswith("-")), None)
    return subcommand == "serve"


def _run_fastmcp_serve(argv: list[str]) -> None:
    """Parse the ``serve`` flags and run a2kay's FastMCP server (blocking).

    Mirrors a2kit's ``serve`` option surface (``--transport`` / ``--host`` /
    ``--port``, plus an optional ``--internal-uds`` socket-path override — serve
    otherwise computes a per-vault path); a2kit-era flags the FastMCP path does
    not consume are tolerated and ignored. ``build_components`` (inside
    ``serve``) opens the DuckDB sidecars eagerly, so an already-running session
    surfaces as :class:`OwnerConflictError` — refused cleanly on stderr, never an
    opaque ``-32000``.
    """
    parser = argparse.ArgumentParser(prog="a2kay serve", add_help=False)
    parser.add_argument("--transport", default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--internal-uds", default=None)
    # argv[0] is the "serve" token; parse the rest, ignoring unknown a2kit-era flags.
    args, _ignored = parser.parse_known_args([tok for tok in argv if tok != "serve"])
    try:
        serve(transport=args.transport, host=args.host, port=args.port, spoke_uds=args.internal_uds)
    except OwnerConflictError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def main() -> None:
    """Run the a2kay CLI, or a2kay's own FastMCP server for ``serve``.

    Any ``a2kay serve`` (incl. ``--internal-uds``) is served by a2kay's FastMCP
    path — public listener + co-resident spoke, no a2kit (sunset Phases 4-5).
    Every other command runs the a2kit App path until the CLI migrates (Phase 6).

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

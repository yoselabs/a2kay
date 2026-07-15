"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import sys

import a2kit

from a2kay.app import build_app
from a2kay.core.typed_errors import OwnerConflictError


def main() -> None:
    """Run the a2kay CLI via a2kit's standard runner.

    ``build_app`` opens the DuckDB sidecars eagerly; if another process on this vault
    already holds the write lock, that surfaces as :class:`OwnerConflictError`. Until
    the local-owner bridge lands, only one session per vault is supported, so we refuse
    with a clear message on stderr and a non-zero exit — never an opaque `-32000`
    traceback. (stdout is the MCP protocol channel; diagnostics go to stderr.)
    """
    try:
        app = build_app()
    except OwnerConflictError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    a2kit.run(app)


if __name__ == "__main__":
    main()

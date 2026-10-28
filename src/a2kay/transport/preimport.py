"""The imports a first request would pay for, made before the server is ready (a2kay-6x01.48).

An import holds the GIL, and a native library's load (``onnxruntime``, ``llama_cpp`` with its
``libllama``) is a disk read of tens of MB that holds it for most of a second to two on a cold cache.
Done on the first ``find`` or inside the model warm-up, it stalls the event loop for every client.
Serve's ``imports`` stage runs :func:`load` in a thread before the vault opens, when nothing but
``/healthz`` is published.

The lists are measured, not guessed: the modules a real server imported after ``ready`` while it warmed
and answered its first requests (``tests/transport/test_preimport.py`` names them). The model
*weights* are not here: opening them is a load that releases the GIL, and it stays in the warm-up
because making ``ready`` wait for it would add seconds on a cold file.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
from typing import TYPE_CHECKING

from a2kay.transport.stage_log import STARTUP_LOGGER

if TYPE_CHECKING:
    from collections.abc import Iterable

#: The native libraries the rerankers and the embedder load: onnxruntime, and llama.cpp (its ``libllama`` opens on import).
MODEL_STACK = ("onnxruntime", "llama_cpp")
#: FastMCP imports these on the first ``tools/list`` and the first tool call.
FIRST_REQUEST = (
    "fastmcp.server.providers.prefab_synthesis",
    "fastmcp.server.middleware.tool_injection",
    "fastmcp.server.tasks.routing",
    "fastmcp.server.tasks.handlers",
    "fastmcp.apps.app",
)


#: A name no module has: looking it up makes every path finder list its directory.
_ABSENT = "a2kay_absent_path_probe"


def list_sys_path() -> None:
    """List every ``sys.path`` directory now, so no later import pays for it on the loop.

    ``FileFinder`` lists a directory the first time an import reaches it, and again when its mtime changed.
    The 2.48 s stall the Mac showed after ready, in ``importlib._fill_cache`` under ``find_spec``, is
    hypothesised to be that listing of a slow ``sys.path`` directory (a2kay-6x01.54). A lookup of a name no
    directory holds walks them all, so each fills its cache here, in the imports-stage thread."""
    try:
        _ = importlib.util.find_spec(_ABSENT)
    except Exception:  # a path entry that cannot be read is the import's to report, never startup's
        logging.getLogger(STARTUP_LOGGER).warning("imports: sys.path not listed ahead of the first request", exc_info=True)


def load(names: Iterable[str]) -> None:
    """Import each of ``names`` now (blocking), every one even when an earlier one fails.

    A name that cannot be imported (a model library the install lacks) is logged once, with the rest, at
    the end; startup never fails on it, and the code that needs the library fails loud where it uses it."""
    list_sys_path()
    failed: list[str] = []
    for name in names:
        try:
            _ = importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 — any import failure is reported, none stops the others
            failed.append(f"{name} ({exc})")
    if failed:
        logging.getLogger(STARTUP_LOGGER).warning("imports: not imported, left to the code that uses them: %s", "; ".join(failed))


__all__ = ["FIRST_REQUEST", "MODEL_STACK", "list_sys_path", "load"]

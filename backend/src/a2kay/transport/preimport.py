from __future__ import annotations

import importlib
import importlib.util
import logging
from typing import TYPE_CHECKING

from a2kay.transport.stage_log import STARTUP_LOGGER

if TYPE_CHECKING:
    from collections.abc import Iterable

MODEL_STACK = ("onnxruntime", "llama_cpp")
FIRST_REQUEST = (
    "fastmcp.server.providers.prefab_synthesis",
    "fastmcp.server.middleware.tool_injection",
    "fastmcp.server.tasks.routing",
    "fastmcp.server.tasks.handlers",
    "fastmcp.apps.app",
)


_ABSENT = "a2kay_absent_path_probe"


def list_sys_path() -> None:
    try:
        _ = importlib.util.find_spec(_ABSENT)
    except Exception:
        logging.getLogger(STARTUP_LOGGER).warning("imports: sys.path not listed ahead of the first request", exc_info=True)


def load(names: Iterable[str]) -> None:
    list_sys_path()
    failed: list[str] = []
    for name in names:
        try:
            _ = importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name} ({exc})")
    if failed:
        logging.getLogger(STARTUP_LOGGER).warning("imports: not imported, left to the code that uses them: %s", "; ".join(failed))


__all__ = ["FIRST_REQUEST", "MODEL_STACK", "list_sys_path", "load"]

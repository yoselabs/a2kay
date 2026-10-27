"""The imports the first request would pay for are paid before the server is ready (a2kay-6x01.48).

An import holds the GIL (a native extension's load more so: a cold disk read of tens of MB), so one done on
the first ``find`` stalls the event loop for every client. The names below were measured, not guessed: the
modules a real server imported after ``ready`` on the first request. Serve imports them in its ``imports``
stage, in a thread, before it opens the vault.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING

import pytest

from a2kay import serve
from a2kay.transport import preimport
from a2kay.transport.readiness import Readiness

if TYPE_CHECKING:
    from pathlib import Path

#: Imported after ready in a profile of the real server, with real models (the model stack, then fastmcp's first-request modules).
MODEL_STACK = ("onnxruntime", "llama_cpp")
FIRST_REQUEST = (
    "fastmcp.server.providers.prefab_synthesis",
    "fastmcp.server.middleware.tool_injection",
    "fastmcp.server.tasks.routing",
    "fastmcp.server.tasks.handlers",
)


def test_every_module_a_first_request_imported_is_loaded_by_the_preimport() -> None:
    preimport.load(preimport.MODEL_STACK + preimport.FIRST_REQUEST)

    assert set(MODEL_STACK) <= set(preimport.MODEL_STACK)
    assert set(FIRST_REQUEST) <= set(preimport.FIRST_REQUEST)
    assert [name for name in (*MODEL_STACK, *FIRST_REQUEST) if name not in sys.modules] == []


@pytest.mark.parametrize(
    ("fake_models", "expected"),
    [(False, MODEL_STACK + FIRST_REQUEST), (True, FIRST_REQUEST)],
    ids=["real models", "fake models"],
)
def test_the_imports_stage_runs_before_the_vault_opens_and_skips_the_model_stack_for_fake_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_models: bool, expected: tuple[str, ...]
) -> None:
    if fake_models:
        monkeypatch.setenv("A2KAY_FAKE_MODELS", "1")
    else:
        monkeypatch.delenv("A2KAY_FAKE_MODELS", raising=False)
    loaded: list[str] = []
    monkeypatch.setattr(preimport, "load", loaded.extend)
    readiness = Readiness()
    stages: list[str] = []
    _ = readiness.subscribe(lambda event, stage: stages.append(stage.name) if event == "start" else None)
    server = serve.HttpServer("kay-demo", readiness=readiness, port=0, vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    asyncio.run(server._preimport())

    assert tuple(loaded) == expected
    assert "imports" in stages

"""The imports the first request would pay for are paid before the server is ready (a2kay-6x01.48).

An import holds the GIL (a native extension's load more so: a cold disk read of tens of MB), so one done on
the first ``find`` stalls the event loop for every client. The names below were measured, not guessed: the
modules a real server imported after ``ready`` on the first request. Serve imports them in its ``imports``
stage, in a thread, before it opens the vault.
"""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest

from a2kay import serve
from a2kay.transport import preimport
from a2kay.transport.readiness import Readiness
from a2kay.transport.stage_log import STARTUP_LOGGER

#: Imported after ready in a profile of the real server, with real models (the model stack, then fastmcp's first-request modules).
MODEL_STACK = ("onnxruntime", "llama_cpp")
FIRST_REQUEST = (
    "fastmcp.server.providers.prefab_synthesis",
    "fastmcp.server.middleware.tool_injection",
    "fastmcp.server.tasks.routing",
    "fastmcp.server.tasks.handlers",
    "fastmcp.apps.app",
)


def test_every_module_a_first_request_imported_is_loaded_by_the_preimport() -> None:
    for name in MODEL_STACK:
        _ = pytest.importorskip(name)  # an install without the model extra has nothing to preload
    preimport.load(preimport.MODEL_STACK + preimport.FIRST_REQUEST)

    assert set(MODEL_STACK) <= set(preimport.MODEL_STACK)
    assert set(FIRST_REQUEST) <= set(preimport.FIRST_REQUEST)
    assert [name for name in (*MODEL_STACK, *FIRST_REQUEST) if name not in sys.modules] == []


def test_a_module_that_will_not_import_does_not_stop_the_ones_after_it(caplog: pytest.LogCaptureFixture) -> None:
    present = "fastmcp.server.tasks.handlers"
    sys.modules.pop(present, None)
    names = ("a2kay_absent_library_one", present, "a2kay_absent_library_two")

    with caplog.at_level(logging.WARNING, logger=STARTUP_LOGGER):
        preimport.load(names)  # startup survives: nothing is raised

    assert present in sys.modules
    reports = [r.getMessage() for r in caplog.records]
    assert len(reports) == 1  # once, for all of them
    assert "a2kay_absent_library_one" in reports[0]
    assert "a2kay_absent_library_two" in reports[0]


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


def test_load_lists_every_sys_path_directory_before_any_import_needs_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a2kay_listed_module.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))  # also drops the finder cache, as a fresh entry has none
    sys.path_importer_cache.pop(str(tmp_path), None)

    preimport.load(())  # no module to import: the listing alone

    finder = sys.path_importer_cache[str(tmp_path)]
    assert "a2kay_listed_module.py" in finder._path_cache  # pyrefly: ignore[missing-attribute]  # the directory was read already


def test_a_sys_path_entry_that_cannot_be_listed_does_not_stop_startup(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(_name: str) -> None:
        msg = "unreadable"
        raise OSError(msg)

    monkeypatch.setattr(preimport.importlib.util, "find_spec", refuse)
    with caplog.at_level(logging.WARNING, logger=STARTUP_LOGGER):
        preimport.load(())

    assert len(caplog.records) == 1


@pytest.mark.slow  # a fresh interpreter (about 2 s alone, over 3.5 s in the parallel gate): only there is a module left to import
def test_a_first_request_after_ready_imports_no_third_party_module(tmp_path: Path) -> None:
    # A fresh interpreter, because only there is anything left to import: serve with fake models, then the
    # first initialize, tools/list and tool calls over HTTP. A module they pull in is an import on the loop
    # (a2kay-6x01.54); it belongs in `preimport.FIRST_REQUEST`. Out of the gate (`uv run pytest -m slow`); the gate
    # pins the lists above and the directory listing instead.
    probe = Path(__file__).with_name("_first_request_probe.py")
    run = subprocess.run([sys.executable, str(probe), str(tmp_path)], capture_output=True, text=True, timeout=120, check=False)

    assert run.returncode == 0, run.stderr[-2000:]
    assert json.loads(run.stdout.splitlines()[-1]) == []

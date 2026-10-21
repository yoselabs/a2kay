"""scripts/image_layers.py: the workflow's proof that a build reused the dependency layer (ADR 0066 decision 7)."""

from __future__ import annotations

import importlib.util
import runpy
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "image_layers.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("image_layers", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["image_layers"] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


layers = _load()

BASE_STEPS = [("sha256:" + "a" * 64, "ADD rootfs"), ("sha256:" + "b" * 64, "RUN apt-get install git")]


def _image(ref: str, deps_digest: str, revision: str = "base0000") -> layers.Image:
    steps = [
        *BASE_STEPS,
        (deps_digest, "RUN uv venv && uv pip sync --compile-bytecode /tmp/pylock.toml"),
        ("sha256:" + ref[-1] * 64, "COPY src"),
    ]
    return layers.Image(ref, revision, [layers.Layer(digest, 1_000_000, step) for digest, step in steps])


class _Registry(layers.Registry):
    def __init__(self, *images: layers.Image) -> None:
        self._images = {image.ref: image for image in images}

    def image(self, ref: str) -> layers.Image | None:
        return self._images.get(ref)


@pytest.mark.parametrize(
    ("new_deps", "inputs_changed", "base_present", "code"),
    [
        pytest.param("sha256:" + "d" * 64, False, True, 0, id="the dependency layer is the base's blob: reused"),
        pytest.param("sha256:" + "e" * 64, False, True, 1, id="rebuilt while uv.lock and the Dockerfile did not change: fails"),
        pytest.param("sha256:" + "e" * 64, True, True, 0, id="rebuilt because an input changed: passes"),
        pytest.param("sha256:" + "e" * 64, None, True, 0, id="the base commit is not in the checkout: warns, passes"),
        pytest.param("sha256:" + "e" * 64, False, False, 0, id="no base image yet: nothing to compare"),
    ],
)
def test_check_fails_only_a_needless_dependency_rebuild(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    new_deps: str,
    inputs_changed: bool | None,
    base_present: bool,
    code: int,
) -> None:
    monkeypatch.setattr(layers, "inputs_changed", lambda _since: inputs_changed)
    images = [_image("sha-new0001", new_deps)]
    if base_present:
        images.append(_image("main", "sha256:" + "d" * 64))

    assert layers.check(_Registry(*images), "sha-new0001", "main") == code
    out = capsys.readouterr().out
    assert ("::error::" in out) == (code == 1)


def test_help_prints_usage_and_an_unknown_flag_is_refused(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)  # --help reads no registry
    for argv, code in ((["--help"], 0), (["--bogus"], 2)):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
        with pytest.raises(SystemExit) as exited:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        assert exited.value.code == code
    assert "usage: image_layers.py" in capsys.readouterr().out

"""The running environment against uv.lock: which installed distributions are not the locked version."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.lock_drift import LockDrift, check, find_lock

if TYPE_CHECKING:
    from pathlib import Path

_LOCK = """\
version = 1

[[package]]
name = "a2kay"
version = "0.1.0"
source = { editable = "." }

[[package]]
name = "onnxruntime"
version = "1.20.1"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "llama-cpp-python"
version = "0.3.36"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "llama-cpp-python"
version = "0.3.35"
source = { registry = "https://abetlen.github.io/llama-cpp-python/whl/cpu" }

[[package]]
name = "ruff"
version = "0.9.0"
source = { registry = "https://pypi.org/simple" }
"""


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    path = tmp_path / "uv.lock"
    _ = path.write_text(_LOCK)
    return path


def _installed(**versions: str):
    return lambda: {name.replace("_", "-"): v for name, v in versions.items()}


# (what is installed, the verdict, what the report names)
_CASES = [
    pytest.param({"onnxruntime": "1.20.1"}, "ok", [], id="the locked version"),
    pytest.param({"onnxruntime": "1.31.0"}, "drift", ["onnxruntime 1.31.0 installed, 1.20.1 locked"], id="another version"),
    pytest.param({"llama-cpp-python": "0.3.35"}, "ok", [], id="any of a package's locked versions (one per platform)"),
    pytest.param(
        {"llama-cpp-python": "0.3.99"},
        "drift",
        ["llama-cpp-python 0.3.99 installed, 0.3.35 or 0.3.36 locked"],
        id="none of them",
    ),
    pytest.param({"requests": "9.9"}, "ok", [], id="a package the lock does not know"),
    pytest.param({"a2kay": "7.0"}, "ok", [], id="the project itself (editable, so it has no locked version)"),
    pytest.param({}, "ok", [], id="a locked package that is not installed (a dev tool, a marker, an extra)"),
    pytest.param(
        {"onnxruntime": "1.31.0", "ruff": "0.1.0"},
        "drift",
        ["onnxruntime 1.31.0 installed, 1.20.1 locked", "ruff 0.1.0 installed, 0.9.0 locked"],
        id="every difference, by name",
    ),
]


@pytest.mark.parametrize(("installed", "state", "named"), _CASES)
def test_check_names_each_installed_version_the_lock_does_not_pin(
    lock: Path, installed: dict[str, str], state: str, named: list[str]
) -> None:
    drift = check(lock, installed=lambda: installed)

    assert drift.state == state
    assert [m.describe() for m in drift.mismatches] == named


def test_without_a_lock_nothing_is_checked(tmp_path: Path) -> None:
    drift = check(tmp_path / "missing.lock", installed=_installed(onnxruntime="1.31.0"))

    assert drift.state == "unchecked"
    assert "no uv.lock" in drift.summary()


def test_a_lock_that_cannot_be_read_is_unchecked_not_a_crash(tmp_path: Path) -> None:
    broken = tmp_path / "uv.lock"
    _ = broken.write_text("[[package]\nname =")

    assert check(broken, installed=_installed()).state == "unchecked"


def test_the_summary_tells_the_owner_what_to_run(lock: Path) -> None:
    drift = check(lock, installed=_installed(onnxruntime="1.31.0"))

    assert drift.summary() == (
        "environment differs from uv.lock: onnxruntime 1.31.0 installed, 1.20.1 locked; reinstall the locked set with `just install-owner`"
    )
    assert check(lock, installed=_installed(onnxruntime="1.20.1")).summary() == "environment matches uv.lock (3 pins)"


def test_the_wire_form_is_what_healthz_carries(lock: Path) -> None:
    drift = check(lock, installed=_installed(onnxruntime="1.31.0"))

    assert drift.to_json() == {"state": "drift", "differs": ["onnxruntime 1.31.0 installed, 1.20.1 locked"]}
    assert LockDrift("ok", ()).to_json() == {"state": "ok"}


def test_find_lock_is_the_checkout_beside_the_code(tmp_path: Path) -> None:
    src_file = tmp_path / "repo" / "src" / "a2kay" / "core" / "lock_drift.py"
    src_file.parent.mkdir(parents=True)
    assert find_lock(src_file) is None  # an image or a wheel: no uv.lock beside the code
    _ = (tmp_path / "repo" / "uv.lock").write_text("")
    _ = (tmp_path / "repo" / "pyproject.toml").write_text("")
    assert find_lock(src_file) == tmp_path / "repo" / "uv.lock"

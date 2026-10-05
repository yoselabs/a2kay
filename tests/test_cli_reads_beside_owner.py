"""A CLI read verb runs while another process owns the vault (serve-single-owner).

The owner holds the lock and the graph; the CLI opens the graph read-only, runs no index
pass and reads the owner's last commit. A CLI write still refuses. The owner here is a
real second process that built its `Components` and holds them — what `a2kay serve` does.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components
from a2kay.cli import verbs
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_OWNER = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from a2kay.app import build_components
    c = build_components(sys.argv[1], vault_root=Path(sys.argv[2]), config_root=Path(sys.argv[3]))
    print("READY", flush=True)
    sys.stdin.readline()
    c.close()
    """
)


@pytest.fixture
def owned(tmp_path: Path) -> Iterator[list[str]]:
    """A vault with project "Acme Rollout" (project/7) owned by another process; yields the CLI's global flags."""
    vault, config = tmp_path / "vault", tmp_path / "config"
    c = init_and_build("kay-demo", vault_root=vault, config_root=config)
    run(c.entity_router.create(type_="project", id_="7", title="Acme Rollout"))
    c.close()
    owner = subprocess.Popen(
        [sys.executable, "-c", _OWNER, "kay-demo", str(vault), str(config)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert owner.stdout is not None
        assert owner.stdout.readline().strip() == "READY"
        yield ["--vault", str(vault), "--config", str(config), "--instance", "kay-demo"]
    finally:
        assert owner.stdin is not None
        owner.stdin.write("\n")
        owner.stdin.flush()
        owner.wait(timeout=30)


def test_doctor_and_locate_read_the_graph_while_a_server_runs(owned: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """serve-single-owner "Doctor reads the graph while a server runs"."""
    verbs.main([*owned, "graph", "doctor"])
    out = capsys.readouterr()
    assert "already serving" not in out.err
    assert out.out.strip()

    assert verbs.main([*owned, "admin", "locate", "--ref", "project/7"]) == 0
    out = capsys.readouterr()
    assert "already serving" not in out.err
    assert "Projects/" in out.out


def test_a_cli_write_still_refuses(owned: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """serve-single-owner "A CLI write still refuses"."""
    before = sorted(p.relative_to(tmp_path) for p in (tmp_path / "vault").rglob("*.md"))
    assert verbs.main([*owned, "entity", "create", "--type", "project", "--id", "8", "--title", "Zephyr Pilot"]) == 1
    assert "already serving" in capsys.readouterr().err
    assert sorted(p.relative_to(tmp_path) for p in (tmp_path / "vault").rglob("*.md")) == before


def test_a_reader_never_writes_the_graph(owned: list[str], tmp_path: Path) -> None:
    reader = build_components("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", reader=True)
    try:
        assert reader.owner is None
        assert reader.graph.get_node("kay://entity/project/7") is not None
        with pytest.raises(Exception, match="readonly"):
            reader.graph.set_prop("kay://entity/project/7", "status", "done")
    finally:
        reader.close()


def _audited(config: Path) -> list[str]:
    log = config / "a2kay" / "kay-demo" / "audit.jsonl"
    return [line for line in log.read_text(encoding="utf-8").splitlines() if "admin.locate" in line] if log.exists() else []


def test_a_read_beside_a_server_leaves_no_audit_line(owned: list[str], tmp_path: Path) -> None:
    """audit-log "A read beside a server leaves no line"."""
    assert verbs.main([*owned, "admin", "locate", "--ref", "project/7"]) == 0
    assert _audited(tmp_path / "config") == []


def test_a_reader_deletes_nothing(owned: list[str], tmp_path: Path) -> None:
    """store-lifecycle "A reader deletes nothing"."""
    old = tmp_path / "config" / "a2kay" / "kay-demo" / "audit.duckdb"
    old.write_bytes(b"fictional old log")
    assert verbs.main([*owned, "admin", "locate", "--ref", "project/7"]) == 0
    assert old.exists()

"""Attach-time version-skew handshake (owner bridge §5).

A long-lived server can outlive a ``git pull``. A client that is **newer** than the
server it attaches to must REFUSE — loudly, with a *restart* instruction — rather
than run against stale code or unilaterally kill a server other sessions share. The
server advertises an **orderable** build identity (a git commit count) on the
standard ``initialize`` lifecycle (``serverInfo.version``), so "newer" is decidable.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.serve import build_serve_server
from a2kay.transport.endpoint import MCP_PATH, serve_mcp
from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net


def _bump(identity: str, by: int) -> str:
    """``identity`` with its git commit count shifted by ``by`` (a synthetic build)."""
    base, _, local = identity.partition("+")
    count, _, sha = local.partition(".")
    return f"{base}+{int(count) + by}.{sha}"


class TestCheckAttachVersion:
    def test_newer_client_refuses_with_restart_instruction(self) -> None:
        server = "0.1.0+100.gabc1234"
        client = _bump(server, +5)
        with pytest.raises(ServerVersionSkewError) as exc:
            check_attach_version(client, server)
        text = str(exc.value)
        assert "restart" in text.lower()  # directs the human to restart the server
        assert server in text  # names the stale server build
        assert client in text  # …and the newer client build

    @pytest.mark.parametrize(
        "by",
        [-5, 0],  # never lock out a behind client; an equal identity does not raise
        ids=["older-client-attaches", "equal-identity-attaches"],
    )
    def test_a_client_that_is_not_newer_attaches(self, by: int) -> None:
        server = "0.1.0+100.gabc1234"
        check_attach_version(_bump(server, by), server)

    def test_undecidable_identity_is_tolerated(self) -> None:
        # An installed wheel advertises a bare version (no git suffix) — skew is
        # undecidable, so we attach rather than lock anyone out.
        check_attach_version("0.1.0", "0.1.0+100.gabc1234")
        check_attach_version("0.1.0+100.gabc1234", "0.1.0")
        check_attach_version("0.1.0", "0.1.0")
        check_attach_version("0.1.0+100.gabc1234", None)


class TestBuildIdentity:
    def test_reflects_the_git_checkout(self) -> None:
        ident = build_identity()
        assert ident.split("+")[0] == "0.1.0"
        if "+" in ident:  # the normal test env (a git checkout) → orderable suffix
            count, _, sha = ident.split("+", 1)[1].partition(".")
            assert count.isdigit()
            assert sha.startswith("g")

    @pytest.mark.parametrize(
        ("env", "expected"),
        [
            ({"A2KAY_BUILD_COUNT": "158", "A2KAY_BUILD_COMMIT": "8d2c874"}, "0.1.0+158.g8d2c874"),
            ({"A2KAY_BUILD_COUNT": "158"}, "0.1.0"),
            ({"A2KAY_BUILD_COMMIT": "8d2c874"}, "0.1.0"),
            ({"A2KAY_BUILD_COUNT": "", "A2KAY_BUILD_COMMIT": "8d2c874"}, "0.1.0"),
            ({}, "0.1.0"),
        ],
        ids=["image-build", "count-only", "commit-only", "empty-count", "neither"],
    )
    def test_without_a_repository_reads_the_build_env(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str], expected: str
    ) -> None:
        """An image has no ``.git``: the commit passed at build is its identity (ADR 0065 decision 7)."""
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        assert build_identity(tmp_path) == expected

    def test_a_repository_outranks_the_build_env(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        import subprocess  # noqa: PLC0415

        git = ["git", "-C", str(tmp_path), "-c", "user.name=S", "-c", "user.email=s@example.com"]
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
        (tmp_path / "code.py").write_text("x = 1\n")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "code"], check=True)
        from_git = build_identity(tmp_path)
        monkeypatch.setenv("A2KAY_BUILD_COUNT", "999")
        monkeypatch.setenv("A2KAY_BUILD_COMMIT", "fffffff")
        assert build_identity(tmp_path) == from_git
        assert from_git.startswith("0.1.0+1.g")


def test_server_advertises_orderable_identity_and_handshake_refuses_newer(tmp_path: Path) -> None:
    """End to end: the real serve server advertises ``build_identity()`` on the wire;
    a client reads it and the handshake refuses a synthetically-newer client."""
    c = init_and_build("skew", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            client = Client(StreamableHttpTransport(url))
            async with client:
                assert client.initialize_result is not None
                advertised = client.initialize_result.serverInfo.version
                assert advertised == build_identity()  # the orderable identity, over the real wire
                # Same identity → attaches; a newer client → refused with a restart instruction.
                check_attach_version(advertised, advertised)
                with pytest.raises(ServerVersionSkewError):
                    check_attach_version(_bump(advertised, +1), advertised)

    asyncio.run(scenario())


def test_a_docs_only_commit_leaves_the_identity_alone(tmp_path: Path) -> None:
    import subprocess  # noqa: PLC0415

    git = ["git", "-C", str(tmp_path), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    (pkg / "code.py").write_text("x = 1\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "code"], check=True)
    before = build_identity(pkg)
    (tmp_path / "README.md").write_text("docs\n")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "docs"], check=True)
    assert build_identity(pkg) == before
    (pkg / "code.py").write_text("x = 2\n")
    subprocess.run([*git, "commit", "-qam", "code again"], check=True)
    assert build_identity(pkg) != before


@pytest.mark.parametrize("leak", ["GIT_DIR", "GIT_WORK_TREE"])
def test_a_hooks_git_variables_leave_the_identity_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, leak: str) -> None:
    """A git hook exports GIT_DIR and its kin; the identity still counts a2kay's own tree (a2kay-ftqi)."""
    import subprocess  # noqa: PLC0415

    def repo(root: Path, commits: int) -> Path:
        git = ["git", "-C", str(root), "-c", "user.name=S", "-c", "user.email=s@example.com"]
        pkg = root / "src" / "pkg"
        pkg.mkdir(parents=True)
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
        for n in range(commits):
            (pkg / "code.py").write_text(f"x = {n}\n")
            subprocess.run([*git, "add", "-A"], check=True)
            subprocess.run([*git, "commit", "-q", "-m", f"code {n}"], check=True)
        return pkg

    pkg, other = repo(tmp_path / "a2kay", 1), repo(tmp_path / "other", 3)
    expected = build_identity(pkg)
    monkeypatch.setenv(leak, str(other.parents[1] / ".git") if leak == "GIT_DIR" else str(other.parents[1]))
    assert build_identity(pkg) == expected


def _repo_with_lock(root: Path, lock: str) -> Path:
    import subprocess  # noqa: PLC0415

    git = ["git", "-C", str(root), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    pkg = root / "src" / "pkg"
    pkg.mkdir(parents=True)
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    (pkg / "code.py").write_text("x = 1\n")
    (root / "uv.lock").write_text(lock)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "code"], check=True)
    return pkg


def test_the_identity_carries_the_lock_hash_and_a_lock_edit_changes_it(tmp_path: Path) -> None:
    """A dependency change with no src commit is still a different build (a2kay-p0h0.1)."""
    pkg = _repo_with_lock(tmp_path, "version = 1\n")
    before = build_identity(pkg)
    assert before.startswith("0.1.0+1.g")
    assert ".l" in before.rsplit("+", 1)[1]
    (tmp_path / "uv.lock").write_text("version = 1\n# bumped\n")
    assert build_identity(pkg) != before


def test_a_lock_commit_counts_as_a_new_build(tmp_path: Path) -> None:
    import subprocess  # noqa: PLC0415

    pkg = _repo_with_lock(tmp_path, "version = 1\n")
    (tmp_path / "uv.lock").write_text("version = 1\n# bumped\n")
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qam", "lock"], check=True
    )
    assert build_identity(pkg).startswith("0.1.0+2.g")


class TestLockSkew:
    def test_equal_commit_count_with_another_lock_refuses_and_says_reinstall(self) -> None:
        with pytest.raises(ServerVersionSkewError, match=r"uv\.lock"):
            check_attach_version("0.1.0+100.gabc1234.laaaaaaaa", "0.1.0+100.gabc1234.lbbbbbbbb")

    @pytest.mark.parametrize(
        ("client", "server"),
        [
            ("0.1.0+100.gabc1234.laaaaaaaa", "0.1.0+100.gabc1234.laaaaaaaa"),
            ("0.1.0+100.gabc1234.laaaaaaaa", "0.1.0+100.gabc1234"),
            ("0.1.0+99.gabc1234.laaaaaaaa", "0.1.0+100.gabc1234.lbbbbbbbb"),
        ],
        ids=["same-lock", "server-without-lock-hash", "older-client"],
    )
    def test_the_rest_attaches(self, client: str, server: str) -> None:
        check_attach_version(client, server)

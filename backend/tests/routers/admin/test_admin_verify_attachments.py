"""`admin.verify_attachments`: every manifest entry against the bytes on disk
(attachments-behind-a-blob-store D8; entity-attachments "The manifest is verifiable")."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from git_porcelain.testing import git as _git

from a2kay.core.files import frontmatter_io
from a2kay.services.files import verify as attachment_verify
from a2kay.wire.models import Attach
from tests._cli import run_cli
from tests._helpers import maps, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import AttachmentVerifyReport

PDF = b"%PDF-1.7\n\x00binary"
POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 12\n"
ATT = "Projects/007-acme-rollout/attachments"


def _vault(tmp_path: Path) -> Components:
    c = init_and_build("verify", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    run(c.entity_router.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))
    src = tmp_path / "_in"
    src.mkdir()
    for name, data in (("deck.pdf", PDF), ("notes.csv", b"a,b\n"), ("gone.pdf", PDF), ("scan.pdf", PDF)):
        (src / name).write_bytes(data)
        version = run(c.entity_router.read(ref="project/7")).meta.version
        run(c.entity_router.update(ref="project/7", version=version, attach=Attach(local_file=str(src / name))))
    return c


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _verdicts(report: AttachmentVerifyReport) -> dict[str, str]:
    return {check.name: check.verdict for check in report.problems}


def test_a_clean_vault_verifies_ok(tmp_path: Path) -> None:
    c = _vault(tmp_path)

    report = run(c.admin_router.verify_attachments())

    assert report.problems == []
    assert report.ok == 4
    assert report.lfs_bytes == 3 * len(PDF)  # the three binaries; the csv is ordinary git content


def test_each_problem_is_named_and_nothing_is_written(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    folder = c.layout.vault_root / ATT
    (folder / "gone.pdf").unlink()
    (folder / "scan.pdf").write_bytes(POINTER)  # an unfetched LFS pointer
    (folder / "stray.png").write_bytes(b"\x89PNG")
    note = c.layout.vault_root / "Projects/007-acme-rollout/README.md"
    doc = frontmatter_io.read(note)
    entries = [dict(e) for e in maps(doc.frontmatter["attachments"])]
    entries[0].pop("sha256")  # deck.pdf, recorded before hashes existed
    frontmatter_io.write(note, doc.with_frontmatter({**doc.frontmatter, "attachments": entries}))
    before = _tree(c.layout.vault_root)

    report = run(c.admin_router.verify_attachments())

    assert _verdicts(report) == {"gone.pdf": "missing", "scan.pdf": "mismatch", "deck.pdf": "unhashed", "stray.png": "unrecorded"}
    assert report.ok == 1
    assert _tree(c.layout.vault_root) == before


def test_binary_bytes_under_a_text_name_are_reported(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    csv = c.layout.vault_root / ATT / "notes.csv"
    csv.write_bytes(b"a,b\n\x00")
    note = c.layout.vault_root / "Projects/007-acme-rollout/README.md"
    doc = frontmatter_io.read(note)
    entries = [dict(e) for e in maps(doc.frontmatter["attachments"])]
    for entry in entries:
        if entry["name"] == "notes.csv":
            entry["sha256"] = hashlib.sha256(csv.read_bytes()).hexdigest()
    frontmatter_io.write(note, doc.with_frontmatter({**doc.frontmatter, "attachments": entries}))

    report = run(c.admin_router.verify_attachments())

    assert _verdicts(report) == {"notes.csv": "binary_as_text"}


def test_backfill_records_missing_hashes_in_one_commit(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    note = vault / "Projects/007-acme-rollout/README.md"
    doc = frontmatter_io.read(note)
    entries = [{k: v for k, v in dict(e).items() if k != "sha256"} for e in maps(doc.frontmatter["attachments"])]
    frontmatter_io.write(note, doc.with_frontmatter({**doc.frontmatter, "attachments": entries}))
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "old manifests")
    head = _git(vault, "rev-parse", "HEAD")

    report = run(c.admin_router.verify_attachments(backfill=True))

    assert report.backfilled == 4
    recorded = {e["name"]: e["sha256"] for e in maps(frontmatter_io.read(note).frontmatter["attachments"])}
    assert recorded["deck.pdf"] == hashlib.sha256(PDF).hexdigest()
    assert _git(vault, "rev-list", "--count", f"{head.strip()}..HEAD").strip() == "1"
    assert _git(vault, "show", "--name-only", "--format=", "HEAD").split() == ["Projects/007-acme-rollout/README.md"]
    assert run(c.admin_router.verify_attachments()).problems == []


def test_backfill_works_from_the_manifest_as_it_stands_when_the_lock_is_taken(tmp_path: Path) -> None:
    # The check ran, then an agent attached another file; backfilling must not write the older manifest back.
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    note = vault / "Projects/007-acme-rollout/README.md"
    doc = frontmatter_io.read(note)
    entries = [{k: v for k, v in dict(e).items() if k != "sha256"} for e in maps(doc.frontmatter["attachments"])]
    frontmatter_io.write(note, doc.with_frontmatter({**doc.frontmatter, "attachments": entries}))
    found = attachment_verify.check(vault, c.ontology.schemas)
    (tmp_path / "late.txt").write_text("attached while the check was done\n", encoding="utf-8")
    version = run(c.entity_router.read(ref="project/7")).meta.version
    run(c.entity_router.update(ref="project/7", version=version, attach=Attach(local_file=str(tmp_path / "late.txt"))))

    filled = run(attachment_verify.backfill_hashes(c.entity_store, vault, c.ontology.schemas, found.unhashed))

    recorded = {e["name"]: e.get("sha256") for e in maps(frontmatter_io.read(note).frontmatter["attachments"])}
    assert filled == 4
    assert "late.txt" in recorded  # the agent's attachment survives
    assert all(recorded.values())


def test_backfill_passes_over_an_entity_that_is_gone(tmp_path: Path) -> None:
    c = _vault(tmp_path)

    assert run(attachment_verify.backfill_hashes(c.entity_store, c.layout.vault_root, c.ontology.schemas, ["kay://entity/project/99"])) == 0


def test_the_cli_exits_non_zero_on_a_problem(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    c.close()
    args = ["admin", "verify_attachments", "--vault", str(vault), "--instance", "verify", "--config", str(tmp_path / "config")]

    clean = run_cli(*args)
    (vault / ATT / "gone.pdf").unlink()
    broken = run_cli(*args)

    assert clean.returncode == 0, clean.stderr
    assert broken.returncode == 1
    assert "gone.pdf" in broken.stdout

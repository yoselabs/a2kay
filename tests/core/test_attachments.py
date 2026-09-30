"""Tests for the path-safety helper (entity-attachments, D-2).

Pure, no-I/O helpers: ``safe_attachment_name`` sanitizes an attachment name to a
bare basename (rejecting empty / ``.`` / ``..`` / separator-bearing names); and
``resolve_within`` resolves a reference and refuses anything escaping the root.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from a2kay.core.attachments import is_text_name, looks_binary, name_collision, resolve_within, safe_attachment_name
from a2kay.core.typed_errors import ValidationError


def test_safe_attachment_name_accepts_plain_basename() -> None:
    assert safe_attachment_name("estimate.xlsx") == "estimate.xlsx"
    assert safe_attachment_name("mic.wav") == "mic.wav"


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b.txt", "../evil", "sub/dir/x", "foo/", "/abs.txt"])
def test_safe_attachment_name_rejects_traversal_and_separators(bad: str) -> None:
    with pytest.raises(ValidationError) as exc:
        safe_attachment_name(bad)
    assert exc.value.details["reason"] == "invalid_attachment_name"


def test_resolve_within_returns_in_tree_path(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    (root / "sub").mkdir(parents=True)
    resolved = resolve_within(root, "sub/file.txt")
    assert resolved == (root / "sub" / "file.txt").resolve()
    assert resolved.is_relative_to(root.resolve())


def test_resolve_within_rejects_dotdot_escape(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    root.mkdir(parents=True)
    with pytest.raises(ValidationError) as exc:
        resolve_within(root, "../../etc/passwd")
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_resolve_within_rejects_absolute_escape(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    root.mkdir(parents=True)
    with pytest.raises(ValidationError) as exc:
        resolve_within(root, "/etc/passwd")
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_resolve_within_accepts_path_base(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    (root / "attachments").mkdir(parents=True)
    resolved = resolve_within(root, Path("attachments") / "x.pdf")
    assert resolved == (root / "attachments" / "x.pdf").resolve()


# --- names, text, collisions (attachments-behind-a-blob-store D2, D4) ----------------


def test_a_decomposed_name_is_stored_composed() -> None:
    decomposed = unicodedata.normalize("NFD", "Résumé.pdf")
    assert decomposed != "Résumé.pdf"
    assert safe_attachment_name(decomposed) == unicodedata.normalize("NFC", "Résumé.pdf")


@pytest.mark.parametrize("name", ["notes.md", "DATA.CSV", "a.Json", "x.yml", "t.tsv", "page.html", "log.ndjson"])
def test_text_names(name: str) -> None:
    assert is_text_name(name)


@pytest.mark.parametrize("name", ["scan.png", "deck.pptx", "genome.vcf.gz", "mic.wav", "noext", "report.pdf"])
def test_binary_names(name: str) -> None:
    assert not is_text_name(name)


def test_looks_binary_reads_a_nul_in_the_first_8_kib() -> None:
    assert looks_binary(b"a,b\n\x00c")
    assert not looks_binary("naïve,café\n".encode())
    assert not looks_binary(b"x" * 8192 + b"\x00")  # past the sniffed head


def test_name_collision_finds_case_and_normalization_twins() -> None:
    existing = ["Report.pdf", unicodedata.normalize("NFC", "Résumé.pdf")]
    assert name_collision(existing, "report.pdf") == "Report.pdf"
    assert name_collision(existing, unicodedata.normalize("NFD", "RÉSUMÉ.pdf")) is not None
    assert name_collision(existing, "Report.pdf") is None  # the same name is an upsert
    assert name_collision(existing, "other.pdf") is None

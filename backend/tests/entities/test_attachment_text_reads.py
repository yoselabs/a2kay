"""A text attachment reads by lines at any size; a .jsonl file is ndjson (attachment-text-reads).

R189's data files were over the 1 MiB wire ceiling, so an MCP-only session could list them and
never read them; under it, a CSV came back as base64 (a2kay-l4hl). A .jsonl file was refused
unless the caller set its type by hand (a2kay-ywik).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.attachments import TEXT_PART_BYTES
from a2kay.wire.models import Attach
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

_ROWS = 40_000


@pytest.fixture
def c(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Components:
    (tmp_path / "drop").mkdir()
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path / "drop"))
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _attached(c: Components, tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / "drop" / name
    path.write_bytes(data)
    ref: str = run(c.entity_router.create(type_="inbox", title="Data", body="x", attach=Attach(local_file=str(path)))).ref
    return ref


def _csv() -> bytes:
    return "".join(f"{i},row number {i},{'x' * 40}\n" for i in range(1, _ROWS + 1)).encode()


def test_a_jsonl_file_attaches_as_ndjson(c: Components, tmp_path: Path) -> None:
    ref = _attached(c, tmp_path, "entities.jsonl", b'{"a": 1}\n{"a": 2}\n')

    assert run(c.entity_router.attachment(ref=ref, format_="link")).media_type == "application/x-ndjson"


def test_a_csv_over_the_wire_ceiling_reads_in_windows(c: Components, tmp_path: Path) -> None:
    data = _csv()
    assert len(data) > 2 * 1024 * 1024
    ref = _attached(c, tmp_path, "data.csv", data)

    first = run(c.entity_router.attachment(ref=ref, format_="text"))

    assert first.line_count == _ROWS
    assert first.text is not None
    assert first.lines is not None
    assert first.text.startswith("1,row number 1,")
    assert len(first.text.encode()) <= TEXT_PART_BYTES
    assert first.text.endswith("\n")
    last = int(first.lines.split("-")[1])
    assert first.lines == f"1-{last}"
    assert first.bytes is None

    second = run(c.entity_router.attachment(ref=ref, format_="text", lines=f"{last + 1}-{last + 2}"))

    assert second.lines == f"{last + 1}-{last + 2}"
    assert second.text == f"{last + 1},row number {last + 1},{'x' * 40}\n{last + 2},row number {last + 2},{'x' * 40}\n"


def test_an_open_range_reads_to_the_end(c: Components, tmp_path: Path) -> None:
    ref = _attached(c, tmp_path, "data.csv", _csv())

    out = run(c.entity_router.attachment(ref=ref, format_="text", lines=f"{_ROWS - 1}"))

    assert out.lines == f"{_ROWS - 1}-{_ROWS}"
    assert out.text is not None
    assert out.text.count("\n") == 2


def test_a_binary_attachment_is_not_text(c: Components, tmp_path: Path) -> None:
    ref = _attached(c, tmp_path, "pic.png", b"\x89PNG\r\n\x1a\n" + bytes(range(256)))

    with pytest.raises(InvalidArgumentError) as err:
        run(c.entity_router.attachment(ref=ref, format_="text"))

    assert 'format="bytes"' in (err.value.hint or "")


@pytest.mark.parametrize("lines", ["0-3", "b-3", "5-2", "999999"])
def test_a_bad_range_is_refused(c: Components, tmp_path: Path, lines: str) -> None:
    ref = _attached(c, tmp_path, "data.csv", b"a\nb\nc\n")

    with pytest.raises(InvalidArgumentError) as err:
        run(c.entity_router.attachment(ref=ref, format_="text", lines=lines))

    assert err.value.details["argument"] == "lines"


def test_lines_without_text_is_refused(c: Components, tmp_path: Path) -> None:
    ref = _attached(c, tmp_path, "data.csv", b"a\nb\n")

    with pytest.raises(InvalidArgumentError) as err:
        run(c.entity_router.attachment(ref=ref, lines="1-2"))

    assert err.value.details["argument"] == "lines"

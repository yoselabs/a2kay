"""a2kay's read sizes (read-fits-a-client): wire bytes, its outline row, its budgets.

The fitting itself — lead, filled opening, outline that folds — is any-markdown's ``Budget``
and tested there; these hold a2kay's measure and constants to it."""

from __future__ import annotations

from a2kay.core.vault import sections


def test_wire_len_is_the_bytes_inside_a_json_string() -> None:
    assert sections.wire_len("abc") == 3
    assert sections.wire_len("ж") == 2  # UTF-8, not escaped
    assert sections.wire_len('a\n"b"') == 8  # \n and each quote escape to two bytes


def test_line_parts_are_measured_in_wire_bytes() -> None:
    line = "слово " * 1000 + "\n"  # two UTF-8 bytes a letter: over 6,000 chars is over 11,000 bytes
    parts = sections.line_parts(line, 5_000)
    assert len(parts) == 3
    assert all(sections.wire_len(line[p.start : p.end]) <= 5_000 for p in parts)


def _big(n: int = 40, per: int = 1000) -> str:
    return "# Big\n" + "".join(f"\n## Part {k}\n\n{'word ' * (per // 5)}\n" for k in range(n))


def test_a_cut_body_shows_whole_leading_sections_up_to_the_budget() -> None:
    body = _big()
    view = sections.budgeted(body, budget=12_000)
    assert view.truncated is True
    assert view.outline is not None
    shown = [k for k in range(40) if f"## Part {k}\n" in view.body]
    assert shown == list(range(len(shown)))
    assert len(shown) >= 8, "the room is used, not left at a 1,500-byte lead"
    assert view.outline[0].id == f"part-{len(shown)}", "the outline lists what the body does not show"
    assert sections.wire_len(view.body) + sum(sections.row_bytes(r) for r in view.outline) <= 12_000


#: A raw machine transcript: one line of ~60K chars under a heading, the fact deep inside.
_RAW = "## Transcript\n\n" + "слово " * 6000 + "больше 20 штук " + "слово " * 4000 + "\n"


def _walk(body: str, id_: str) -> str:
    """Every part a reader reaches from ``id_`` by following outline ids it has not read."""
    seen: set[str] = set()
    read: list[str] = []
    todo = [id_]
    while todo:
        cur = todo.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        view = sections.budgeted_section(body, cur)
        assert view is not None, cur
        read.append(view.body)
        todo += [r.id for r in view.outline or []]
    return "".join(read)


def test_a_line_longer_than_a_part_is_read_to_its_end() -> None:
    assert "больше 20 штук" in _walk(_RAW, "transcript")


def test_each_part_of_a_long_line_comes_back_whole() -> None:
    view = sections.budgeted_section(_RAW, "lines:3-3")
    assert view is not None and view.outline
    for row in view.outline:
        part = sections.budgeted_section(_RAW, row.id)
        assert part is not None and not part.truncated, row.id
        assert sections.wire_len(part.body) <= sections.PART_BYTES

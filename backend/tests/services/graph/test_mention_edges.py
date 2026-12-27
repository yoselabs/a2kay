"""A body link is a mention; a declared relation keeps its relation name.

`wikilink` used to be both an `edge_type` (this edge came from the body) and an
`origin` value (this reference was SPELLED as `[[...]]`). Those are
different facts — a frontmatter `about` authored as `[[project/136]]` is a
declared relation that happens to be written as a link — so the word meant two
things at once. `edge_type` now names the kind of claim and only that.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._helpers import one_row
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

_NOTE = "---\ntype: note\ntitle: N\n---\n"


def _note(v: Vault, body: str) -> None:
    v.write("Notes/n1.md", _NOTE + body)
    v.reindex()


def _edges(v: Vault) -> list[tuple[str, str, bool]]:
    rows = v.graph._conn.execute(
        "SELECT edge_type, origin, target_uri IS NOT NULL FROM edge WHERE source_uri LIKE '%note/n1' ORDER BY edge_type",
    ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def test_a_resolved_body_link_is_a_bound_mention(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    v.write("Notes/n2.md", "---\ntype: note\ntitle: Target\n---\n")
    _note(v, "See [[n2]].\n")
    assert ("mention", "wikilink", True) in _edges(v)


def test_an_unresolved_body_link_is_a_pending_mention(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    _note(v, "See [[nobody-here]].\n")
    assert ("mention", "wikilink", False) in _edges(v)


def test_nothing_is_stored_with_the_wikilink_edge_type(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    _note(v, "See [[nobody-here]] and [[also-gone]].\n")
    count = one_row(v.graph._conn, "SELECT count(*) FROM edge WHERE edge_type = 'wikilink'")
    assert count[0] == 0

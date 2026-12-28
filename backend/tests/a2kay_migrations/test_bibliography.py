"""Parsing hand-written bibliographies and finding the citations worth extracting.

Fixtures copy the real shape measured in the migration survey — `### Title` blocks
carrying `- **URL:** / **Date reviewed:** / **Type:** / **Published:** / **Relevance:**`
under `##` category headings — because the parser's only job is to survive three years
of hand-authoring, not to define a format.

The load-bearing behaviour is :func:`shared_citations`. The survey measured 651 of 687
citations as single-owner, so extracting everything would create ~687 entities to
de-duplicate 36 — the exact noise the kernel constitution forbids. "Cited by a second
owner" is the filter that makes an entity earn its keep.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay_migrations.knowledge.bibliography import (
    collect_citations,
    is_usable_url,
    normalize_url,
    parse_bibliography,
    shared_citations,
    slugify,
    to_fields,
)

if TYPE_CHECKING:
    from pathlib import Path

_REAL_SHAPE = """\
# Sources

Pre-filled with sources already cited in R020 so we don't duplicate effort.

## Anthropic Official

### Writing effective tools for AI agents
- **URL:** https://www.anthropic.com/engineering/writing-tools-for-agents
- **Date reviewed:** 2026-03-03 (R020)
- **Type:** article
- **Published:** 2025-09
- **Relevance:** Tool naming, description, parameter design.
- **Key takeaways:** Service-prefixed naming, self-documenting parameters.

### Code execution with MCP
- **URL:** https://www.anthropic.com/engineering/code-execution-with-mcp
- **Date reviewed:** 2026-03-03
- **Type:** article

## Academic Papers

### NLT: Natural Language Tools
- **URL:** https://arxiv.org/abs/2510.14453
- **Type:** paper
"""


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


# --- parsing -----------------------------------------------------------------


def test_parses_the_real_bibliography_shape() -> None:
    cites = parse_bibliography(_REAL_SHAPE, owner_path="Researches/120-mcp", source_path="Researches/120-mcp/sources.md")
    assert len(cites) == 3
    first = cites[0]
    assert first.title == "Writing effective tools for AI agents"
    assert first.url == "https://anthropic.com/engineering/writing-tools-for-agents"
    assert first.kind == "article"
    assert first.published == "2025-09"
    assert first.relevance is not None
    assert first.relevance.startswith("Tool naming")
    assert first.section == "Anthropic Official"
    assert first.owner_path == "Researches/120-mcp"


def test_a_cross_reference_parenthetical_is_not_part_of_the_date() -> None:
    """`- **Date reviewed:** 2026-03-03 (R020)` — the paren is a hand-added xref."""
    cites = parse_bibliography(_REAL_SHAPE, owner_path="o", source_path="o/sources.md")
    assert cites[0].reviewed == "2026-03-03"
    assert cites[1].reviewed == "2026-03-03"


def test_sections_regroup_and_do_not_leak_into_the_previous_citation() -> None:
    cites = parse_bibliography(_REAL_SHAPE, owner_path="o", source_path="o/sources.md")
    assert [c.section for c in cites] == ["Anthropic Official", "Anthropic Official", "Academic Papers"]


def test_a_citation_missing_fields_is_kept_not_dropped() -> None:
    """Three years of hand-authoring; a block with only a title is still a citation."""
    cites = parse_bibliography("### Just a title\n\n### Another\n- **URL:** https://x.test/a\n", owner_path="o", source_path="o/sources.md")
    assert [c.title for c in cites] == ["Just a title", "Another"]
    assert cites[0].url is None


def test_prose_outside_any_citation_is_ignored() -> None:
    cites = parse_bibliography("# Sources\n\nSome preamble.\n\n- a bullet\n", owner_path="o", source_path="o/sources.md")
    assert cites == []


# --- url normalization -------------------------------------------------------


def test_cosmetic_url_differences_fold_together() -> None:
    a = normalize_url("HTTPS://WWW.Example.com/Path/")
    assert a == normalize_url("https://example.com/Path")
    assert a == normalize_url("https://example.com/Path#section")


def test_a_query_string_is_kept_because_it_is_often_identity() -> None:
    assert normalize_url("https://arxiv.org/abs/1?v=2") != normalize_url("https://arxiv.org/abs/1")


# --- the extraction filter ---------------------------------------------------


@pytest.mark.parametrize(
    "files",
    [
        # The whole survey finding: 651 of 687 look like this, and must stay prose.
        pytest.param({"Researches/1-a/sources.md": "### Solo\n- **URL:** https://x.test/solo\n"}, id="one-owner"),
        # Splitting citations across sources.md and references.md corroborates nothing.
        pytest.param(
            {
                "Researches/1-a/sources.md": "### X\n- **URL:** https://x.test/x\n",
                "Researches/1-a/references.md": "### X again\n- **URL:** https://x.test/x\n",
            },
            id="two-bibliographies-in-one-folder-are-one-owner",
        ),
    ],
)
def test_a_citation_with_one_owner_is_not_extracted(tmp_path: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        _write(tmp_path, rel, text)
    assert shared_citations(collect_citations(tmp_path)) == []


def test_a_citation_two_owners_share_is_extracted(tmp_path: Path) -> None:
    _write(tmp_path, "Researches/1-a/sources.md", "### MCP spec\n- **URL:** https://x.test/spec\n")
    _write(tmp_path, "Researches/2-b/sources.md", "### The MCP specification, 2025-11-25\n- **URL:** https://x.test/spec\n")

    shared = shared_citations(collect_citations(tmp_path))
    assert len(shared) == 1
    assert shared[0].owners == ("Researches/1-a", "Researches/2-b")
    # The longest title wins: hand-written bibliographies abbreviate on re-cite.
    assert shared[0].title == "The MCP specification, 2025-11-25"


def test_the_most_cited_come_first(tmp_path: Path) -> None:
    for i in range(3):
        _write(tmp_path, f"Researches/{i}-r/sources.md", "### Hot\n- **URL:** https://x.test/hot\n")
    for i in range(2):
        _write(tmp_path, f"Projects/{i}-p/sources.md", "### Warm\n- **URL:** https://x.test/warm\n")

    shared = shared_citations(collect_citations(tmp_path))
    assert [s.url for s in shared] == ["https://x.test/hot", "https://x.test/warm"]


def test_only_bibliography_filenames_are_read(tmp_path: Path) -> None:
    """A `data-sources.md` note is not a bibliography."""
    _write(tmp_path, "Researches/1-a/data-sources.md", "### Nope\n- **URL:** https://x.test/n\n")
    _write(tmp_path, "Researches/2-b/data-sources.md", "### Nope\n- **URL:** https://x.test/n\n")
    assert collect_citations(tmp_path) == []


# --- the proposed entity -----------------------------------------------------


def test_the_id_is_content_addressed_so_reruns_are_idempotent(tmp_path: Path) -> None:
    _write(tmp_path, "Researches/1-a/sources.md", "### A\n- **URL:** https://x.test/spec\n")
    _write(tmp_path, "Researches/2-b/sources.md", "### A\n- **URL:** https://x.test/spec\n")

    first = shared_citations(collect_citations(tmp_path))[0]
    _write(tmp_path, "Researches/3-c/sources.md", "### A\n- **URL:** https://x.test/spec\n")
    second = shared_citations(collect_citations(tmp_path))[0]
    assert first.id == second.id  # a third citer must not re-key the entity


def test_frontmatter_leaves_strength_unset(tmp_path: Path) -> None:
    """A citation is `corroborated` by default; claiming `documented` would assert
    the vault holds the primary record, which it does not."""
    _write(
        tmp_path,
        "Researches/1-a/sources.md",
        "### Spec\n- **URL:** https://docs.x.test/spec\n- **Relevance:** Authoritative protocol.\n",
    )
    _write(tmp_path, "Researches/2-b/sources.md", "### Spec\n- **URL:** https://docs.x.test/spec\n")

    fm = to_fields(shared_citations(collect_citations(tmp_path))[0])
    assert "strength" not in fm
    assert fm["origin"] == "docs.x.test"
    assert fm["note"] == "Authoritative protocol."


def test_slug_is_filename_safe() -> None:
    assert slugify("NLT: Natural Language Tools (ArXiv 2510.14453)") == "nlt-natural-language-tools-arxiv-2510-14453"
    assert slugify("!!!") == "untitled"


def test_an_unfilled_template_stub_is_not_a_citation(tmp_path: Path) -> None:
    """Three real bibliographies carry `### Source Title` / `**URL:** https://...`.

    Parsed naively the stub becomes the *most*-cited citation in the vault, because
    the same unfilled template appears in several researches — so the extraction
    would promote a placeholder to a shared `source`. Found by running the parser
    against the real vault, not by imagining it.
    """
    for owner in ("Researches/1-a", "Researches/2-b"):
        _write(tmp_path, f"{owner}/sources.md", "### Source Title\n- **URL:** https://...\n")
    assert shared_citations(collect_citations(tmp_path)) == []


def test_a_hostless_url_is_rejected_structurally(tmp_path: Path) -> None:
    assert not is_usable_url("https://...")
    assert not is_usable_url("https://localhost/x")
    assert not is_usable_url("not a url")
    assert is_usable_url("https://arxiv.org/abs/2510.14453")

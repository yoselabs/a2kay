"""The three vault-path rules, stated once (a2kay-641.4).

Each of these was previously answered independently by `graph_indexer`, `reconciler`,
`watcher`, `migration/provenance` and the write side. The rules are non-obvious enough
that restating them per call site is how they drifted — so they are tested here, against
names rather than against a vault, which is why they cannot disagree by what happens to
exist on disk.
"""

from __future__ import annotations

import pytest

from a2kay.core import vault_paths as vp


@pytest.mark.parametrize(
    ("rel", "indexable"),
    [
        ("Projects/136-a2kay/README.md", True),
        ("Researches/159/archive/notes.md", True),  # `archive` deeper down is ordinary content
        ("Profile/me.distilled.md", False),  # derived
        (".a2kay/prompt.md", False),  # config tree
        ("Archive/old/notes.md", False),  # retained but excluded
        ("Projects/136-a2kay/report.pdf", False),  # not markdown
    ],
)
def test_the_walk_predicate(rel: str, indexable: bool) -> None:
    assert vp.is_indexable(rel) is indexable


def test_archive_keys_on_the_first_segment_only() -> None:
    """A folder legitimately named `archive` deeper in the tree is not the vault's Archive."""
    assert vp.is_archived("Archive/x.md")
    assert not vp.is_archived("Researches/159/archive/x.md")
    assert not vp.is_archived("Projects/Archive-of-things/x.md")


def test_config_keys_on_a_directory_not_a_filename() -> None:
    """`.a2kay/prompt.md` is config; a dotfile the user dropped in a folder is theirs."""
    assert vp.is_config(".a2kay/prompt.md")
    assert vp.is_config("Projects/.hidden/x.md")
    assert not vp.is_config("Projects/136/.keep.md")


def test_a_derived_sibling_only_ever_appends() -> None:
    """The suffix goes on the stem, so this can name a new file beside the kernel and
    never the kernel itself."""
    assert vp.derived_sibling("Profile/me.md") == "Profile/me.distilled.md"
    assert vp.is_derived(vp.derived_sibling("Profile/me.md"))
    assert not vp.is_derived("Profile/me.md")


def test_a_derived_file_is_never_indexable() -> None:
    """Derived files must be indexer-skipped AND event-free, or a regen job re-fires on
    its own output. The second half is the one a per-call-site rule keeps losing."""
    assert not vp.is_indexable(vp.derived_sibling("Projects/1-a/README.md"))

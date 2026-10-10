"""The vault-path rules, stated once (a2kay-641.4).

The walk, archive and derived-file rules are covered by the scenarios and the indexer
tests; what is left here is the config rule's one case they do not reach.
"""

from __future__ import annotations

from a2kay.core import vault_paths as vp


def test_config_keys_on_a_directory_not_a_filename() -> None:
    """`.a2kay/prompt.md` is config; a dotfile the user dropped in a folder is theirs."""
    assert vp.is_config(".a2kay/prompt.md")
    assert vp.is_config("Projects/.hidden/x.md")
    assert not vp.is_config("Projects/136/.keep.md")

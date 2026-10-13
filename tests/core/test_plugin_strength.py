"""The plugins' evidence kinds declare `strength` with a default (ADR 0038)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

_PLUGINS = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "plugins"
_YAML = YAML(typ="safe")
_LADDER = "enum[felt < asserted < reported < documented < measured]"


def _strength(plugin: str, kind: str) -> dict[str, object]:
    raw = _YAML.load((_PLUGINS / plugin / "ontology" / f"{kind}.yml").read_text())
    return next(f for f in raw["fields"] if f["name"] == "strength")


def test_an_artifact_is_documented_unless_it_says_otherwise() -> None:
    field = _strength("kernel", "artifact")
    assert field["type"] == _LADDER
    assert field["default"] == "documented"


def test_a_source_ranks_one_tier_below_an_artifact() -> None:
    """source-and-decision-kinds: a citation ranks one tier below a possessed artifact."""
    for plugin in ("kernel", "k"):
        field = _strength(plugin, "source")
        assert field["type"] == _LADDER
        assert field["default"] == "reported"

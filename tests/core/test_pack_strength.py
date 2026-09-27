"""The packs' evidence kinds declare `strength` with a default (ADR 0038)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

_PACKS = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "packs"
_YAML = YAML(typ="safe")


def _strength(pack: str, kind: str) -> dict[str, object]:
    raw = _YAML.load((_PACKS / pack / "ontology" / f"{kind}.yml").read_text())
    return next(f for f in raw["fields"] if f["name"] == "strength")


def test_an_artifact_is_documented_unless_it_says_otherwise() -> None:
    field = _strength("kernel", "artifact")
    assert field["type"] == "enum[asserted < corroborated < documented]"
    assert field["default"] == "documented"


def test_a_source_ranks_one_tier_below_an_artifact() -> None:
    """source-and-decision-kinds: a citation ranks one tier below a possessed artifact."""
    for pack in ("kernel", "k"):
        field = _strength(pack, "source")
        assert field["type"] == "enum[asserted < corroborated < documented]"
        assert field["default"] == "corroborated"

from __future__ import annotations

KIND_RENAMES: dict[str, str] = {"register": "list", "register_item": "list_item"}


FIELD_RENAMES: tuple[tuple[str, str, str, str], ...] = (
    ("org", "relationship", "relationship_type", "string"),
    ("project", "origin", "origin_party", "link["),
)


OLD_FOLDERS = {"registers": "lists", "Registers": "Lists"}

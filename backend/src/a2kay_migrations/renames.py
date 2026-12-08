"""What the register -> list and field-name migrations rename."""

from __future__ import annotations

#: The kinds that were renamed, and what they are now called.
KIND_RENAMES: dict[str, str] = {"register": "list", "register_item": "list_item"}


#: Fields renamed so that one name has one type: (kind, old name, new name, the old type's prefix).
FIELD_RENAMES: tuple[tuple[str, str, str, str], ...] = (
    ("org", "relationship", "relationship_type", "string"),
    ("project", "origin", "origin_party", "link["),
)


OLD_FOLDERS = {"registers": "lists", "Registers": "Lists"}

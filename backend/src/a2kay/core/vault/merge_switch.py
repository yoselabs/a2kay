from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


def record_merge_on(environ: Mapping[str, str] | None = None) -> bool:
    return (os.environ if environ is None else environ).get("A2KAY_SYNC_MERGE") == "records"

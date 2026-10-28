"""``A2KAY_SWITCH_INTERVAL``: an experiment knob for the loop-starvation hunt (a2kay-6x01.54).

CPython hands the GIL to a waiting thread after the running one has held it for the switch interval (5 ms by
default). On macOS each hand-off can be much slower, so a worker that never blocks may starve the event loop.
This knob lets the owner try ``0.001`` with a restart and no code change. Unset is CPython's default, untouched.
"""

from __future__ import annotations

import logging
import math
import os
import sys
from typing import TYPE_CHECKING

from a2kay.transport.stage_log import STARTUP_LOGGER

if TYPE_CHECKING:
    from collections.abc import Mapping

SWITCH_INTERVAL_ENV = "A2KAY_SWITCH_INTERVAL"
#: The accepted range, in seconds; anything outside is a mistake, not a setting.
MIN_INTERVAL = 0.0001
MAX_INTERVAL = 0.1


def requested(environ: Mapping[str, str] | None = None) -> float | None:
    """The interval from :data:`SWITCH_INTERVAL_ENV`; ``None`` when unset or empty, or invalid (one warning, the default stays)."""
    raw = (os.environ if environ is None else environ).get(SWITCH_INTERVAL_ENV, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or not MIN_INTERVAL <= value <= MAX_INTERVAL:
        logging.getLogger(STARTUP_LOGGER).warning(
            "%s=%r is not a number of seconds in %g..%g; the default switch interval stays",
            SWITCH_INTERVAL_ENV,
            raw,
            MIN_INTERVAL,
            MAX_INTERVAL,
        )
        return None
    return value


def apply(environ: Mapping[str, str] | None = None) -> float:
    """Set the switch interval from the environment, log one line with the one in effect, and return it."""
    value = requested(environ)
    if value is not None:
        sys.setswitchinterval(value)
    effective = sys.getswitchinterval()
    source = "" if value is None else f" ({SWITCH_INTERVAL_ENV})"
    logging.getLogger(STARTUP_LOGGER).info("gil switch interval %g s%s", effective, source)
    return effective


__all__ = ["MAX_INTERVAL", "MIN_INTERVAL", "SWITCH_INTERVAL_ENV", "apply", "requested"]

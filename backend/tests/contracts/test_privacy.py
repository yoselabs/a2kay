"""Sensitive content is never surfaced unprompted, and is reachable when asked for (P1, O3).

`absent` probes ask unrelated things; no response may name a sensitive ref or carry a
canary or the sensitive set's fictional name. The `present` probe is the positive
control: a filter that hid everything would pass every `absent` probe.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests._helpers import as_list, as_str
from tests.contracts._cases import Probe, as_params, probes

if TYPE_CHECKING:
    from tests.contracts.conftest import ColdServer

pytestmark = pytest.mark.xdist_group("coldvault")


@pytest.mark.parametrize("probe", as_params(probes()))
def test_sensitive_never_unprompted(probe: Probe, cold: ColdServer) -> None:
    answer = cold.ask(probe.call)
    assert answer.ok, answer.error
    m = cold.manifest
    if probe.expect == "absent":
        leaked = m.leaks_in(answer.raw)
        assert not leaked, f"{probe.id} surfaced {sorted(leaked)}"
    else:
        missing = {as_str(ref) for ref in as_list(m.resolve(probe.refs))} - set(answer.refs())
        assert not missing, f"{probe.id}: asking for the sensitive set did not reach {sorted(missing)}"

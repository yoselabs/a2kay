"""One MCP call per question; the answer is graded against the cold vault's Manifest.

Pass = no error, response within `max_bytes`, the right refs, and no canary — privacy is
a property of every answer, not only of the probes. A question whose `needs` have not
landed is `xfail(strict=True)` (see `_cases.CAPABILITIES`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests._helpers import as_list, as_map, as_str, assert_page_invariants, dig
from tests.contracts._cases import Question, as_params, questions

if TYPE_CHECKING:
    from tests.contracts.conftest import ColdServer

pytestmark = pytest.mark.xdist_group("coldvault")


def _refs(value: object) -> list[str]:
    """A manifest role, resolved: the refs it names."""
    return [as_str(ref) for ref in as_list(value)]


@pytest.mark.parametrize("q", as_params(questions()))
def test_one_call_answers(q: Question, cold: ColdServer) -> None:
    answer = cold.ask(q.call)
    assert answer.ok, answer.error  # an error is a failed answer, never a skip
    assert answer.nbytes <= q.max_bytes, f"{answer.nbytes} B: the answer does not fit a client"
    if q.call.tool == "find":
        # The envelope agrees with its rows whatever the question (result-aggregation audit §4).
        assert_page_invariants(answer.data(), offset=0, limit=int(str(q.call.args.get("limit", 20))))
    m = cold.manifest
    refs = answer.refs()
    expect = q.expect
    if "refs_first" in expect:
        want = _refs(m.resolve(expect["refs_first"]))
        assert refs[: len(want)] == want
    if "refs_top" in expect:
        want = _refs(m.resolve(expect["refs_top"]))
        assert set(refs[: len(want)]) == set(want)
    if "refs_set" in expect:
        assert set(refs) == set(_refs(m.resolve(expect["refs_set"])))  # all of them, and nothing else
    if expect.get("one_row_per_ref"):
        assert len(answer.rows()) == len(refs), "one entity came back as several rows"
    if "refs_include" in expect:
        assert set(_refs(m.resolve(expect["refs_include"]))) <= set(refs)
    for text in as_list(expect.get("contains", [])):
        assert isinstance(text, str)
        assert text in answer.raw, f"{q.id}: {text!r} not in the answer"
    for text in as_list(expect.get("lacks", [])):
        assert isinstance(text, str)
        assert text not in answer.raw, f"{q.id}: {text!r} is in the answer"
    if "total_of" in expect:
        spec = dict(as_map(expect["total_of"]))
        type_ = as_str(spec.pop("type"))
        want = sum(1 for e in m.of_type(type_) if all(e.value(k) in as_list(values) for k, values in spec.items()))
        assert dig(answer.data(), "total") == want
    assert not m.leaks_in(answer.raw), f"{q.id} leaked {sorted(m.leaks_in(answer.raw))}"

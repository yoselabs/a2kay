"""The batch forms of ``create``, ``update``, ``delete``, ``find`` and ``read``: one entry per item."""

from __future__ import annotations

from pydantic import BaseModel

from a2kay.wire.models.find import FindPage
from a2kay.wire.models.lean import Lean
from a2kay.wire.models.read import EntityRead
from a2kay.wire.models.write import CreateResult, DeleteResult, ItemRefusal, WriteResult


class CreateBatchResult(Lean, BaseModel):
    """What ``create(items=…)`` returns: one entry per item, in the order sent — the item's
    :class:`CreateResult`, or its :class:`ItemRefusal`.

    ``warnings`` are those every written item earned (two or more were written), said once here and
    left out of each item's own (a2kay-rded): a cold index warns each observation the same way."""

    results: list[CreateResult | ItemRefusal]
    warnings: list[str] = []

    @classmethod
    def hoisting(cls, results: list[CreateResult | ItemRefusal]) -> CreateBatchResult:
        """The batch of ``results`` with the warnings every written item carries moved to the call."""
        written = [r for r in results if isinstance(r, CreateResult)]
        shared: list[str] = []
        if len(written) > 1:
            shared = [w for w in dict.fromkeys(written[0].warnings) if all(w in r.warnings for r in written)]
        if not shared:
            return cls(results=results)
        kept = [
            r.model_copy(update={"warnings": [w for w in r.warnings if w not in shared]}) if isinstance(r, CreateResult) else r
            for r in results
        ]
        return cls(results=kept, warnings=shared)


class ChangeBatchResult(Lean, BaseModel):
    """What ``update(items=…)`` and ``delete(items=…)`` return: one entry per item, in the order sent: the
    item's :class:`WriteResult` or :class:`DeleteResult`, or its :class:`ItemRefusal`."""

    results: list[WriteResult | DeleteResult | ItemRefusal]


class FindBatchResult(BaseModel):
    """What ``find(queries=…)`` returns: one entry per question, in the order sent: the question's
    :class:`FindPage`, or its :class:`ItemRefusal`."""

    results: list[FindPage | ItemRefusal]


class ReadBatchResult(BaseModel):
    """What ``read(refs=…)`` returns: one entry per ref, in the order sent: the ref's
    :class:`EntityRead`, or its :class:`ItemRefusal`."""

    results: list[EntityRead | ItemRefusal]

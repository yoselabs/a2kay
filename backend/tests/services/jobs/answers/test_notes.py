from __future__ import annotations

import pytest

from a2kay.core.typed_errors import NotFoundError, RestrictedError, VersionConflictError
from a2kay.jobsdk.ctx import LoopbackCtx
from a2kay.services.jobs.answers.notes import note_unapplied_answer
from a2kay.wire.models import EntityMeta, EntityRead


class _Spoke:
    def __init__(self, body: str, refusal: str = "") -> None:
        self.ask = EntityRead(
            ref="ask/1", type="ask", id="1", title="Question", fields={"answer": "yes"}, body=body, meta=EntityMeta(version="v1")
        )
        self.updates: list[dict[str, object]] = []
        self.refusal = refusal

    def invoke(self, name: str, /, **kwargs: object) -> object:
        message = "Fictional withheld name"
        if name == "entity_read":
            assert kwargs == {"ref": "ask/1", "section": "*"}
            if self.refusal == "read":
                raise NotFoundError(message)
            return self.ask.model_dump(mode="json")
        assert name == "entity_update"
        self.updates.append(kwargs)
        if self.refusal == "conflict":
            raise VersionConflictError(message)
        if self.refusal == "restricted":
            raise RestrictedError(message)
        assert kwargs["version"] == self.ask.meta.version
        self.ask = self.ask.model_copy(update={"body": kwargs["body"], "meta": EntityMeta(version="v2")})
        return {"ref": "ask/1", "version": "v2"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("", "Your answer could not be applied: fixed reason.\n"),
        ("Question", "Question\nYour answer could not be applied: fixed reason.\n"),
        (
            "Question\nYour answer could not be applied: old reason.\n\nKeep this.\n",
            "Question\nYour answer could not be applied: fixed reason.\n\nKeep this.\n",
        ),
        (
            "Question\nYour answer could not be applied: fixed reason.\nKeep this.\n",
            "Question\nYour answer could not be applied: fixed reason.\nKeep this.\n",
        ),
    ],
)
def test_a_note_preserves_prose_and_an_identical_note_makes_no_write(body: str, expected: str) -> None:
    spoke = _Spoke(body)
    ctx = LoopbackCtx(spoke=spoke)
    note_unapplied_answer(ctx, "ask/1", "fixed reason")
    assert spoke.ask.body == expected
    assert len(spoke.updates) == (0 if body == expected else 1)
    spoke.updates.clear()
    note_unapplied_answer(ctx, "ask/1", "fixed reason")
    assert spoke.updates == []
    assert spoke.ask.fields["answer"] == "yes"


@pytest.mark.parametrize("refusal", ["read", "conflict", "restricted"])
def test_a_refused_note_keeps_the_answer_and_ask(refusal: str) -> None:
    spoke = _Spoke("Original question.\n", refusal)
    note_unapplied_answer(LoopbackCtx(spoke=spoke), "ask/1", "fixed reason")
    assert spoke.ask.body == "Original question.\n"
    assert spoke.ask.fields["answer"] == "yes"

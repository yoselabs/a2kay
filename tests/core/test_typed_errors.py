from __future__ import annotations

import pytest

from a2kay.core import typed_errors as te


def test_root_class_present() -> None:
    assert issubclass(te.A2KayError, Exception)


@pytest.mark.parametrize(
    "cls",
    [
        te.NotFoundError,
        te.ValidationError,
        te.CardinalityError,
        te.FilePatternCollisionError,
        te.TemplateMissingError,
        te.NoAttachmentError,
        te.ConversionFailedError,
        te.UnknownTypeError,
    ],
)
def test_subclass_of_root(cls: type[Exception]) -> None:
    assert issubclass(cls, te.A2KayError)


def test_raises_and_message_preserved() -> None:
    with pytest.raises(te.NotFoundError, match="missing"):
        msg = "missing"
        raise te.NotFoundError(msg)

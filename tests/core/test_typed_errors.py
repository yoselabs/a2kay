from __future__ import annotations

from typing import get_args

import pytest
from a2effect import ErrorKind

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


def test_every_declared_kind_is_one_a2effect_dispatches() -> None:
    """A misspelled `kind` used to type-check and fail at dispatch (a2kay-z4c).

    `AppError.kind` is `ClassVar[str]` because `a2effect.register_error_kind` lets a
    consumer add one. a2kay registers none, so the open annotation bought nothing and
    cost a mistyped `kind` reaching runtime. `A2KayError` narrows it to `ErrorKind`;
    this is the runtime half, for the subclasses a checker never sees.
    """
    known = set(get_args(ErrorKind))
    subclasses = [cls for cls in vars(te).values() if isinstance(cls, type) and issubclass(cls, te.A2KayError) and cls is not te.A2KayError]
    assert len(subclasses) > 10, "found almost none — the scan is wrong, not the code"
    for cls in subclasses:
        assert cls.kind in known, f"{cls.__name__}.kind={cls.kind!r} is not an a2effect kind"

from __future__ import annotations

from typing import ClassVar

from a2effect import AppError, ErrorKind


class A2KayError(AppError, abstract=True):
    kind: ClassVar[ErrorKind]


class InvalidArgumentError(A2KayError, ValueError):
    kind: ClassVar[ErrorKind] = "input"
    code = "invalid_argument"

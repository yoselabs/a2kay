"""The `history/` use cases, collected from their feature files (see README.md).

The domain runs on real git in every lane, like `@git` (use-case-layer design §3a-revised, 5)."""

import pytest
from pytest_bdd import scenarios

pytestmark = pytest.mark.git

scenarios("history")

"""The `history/` use cases, collected from their feature files (see README.md)."""

import pytest
from pytest_bdd import scenarios

# The history domain is about what git holds: every scenario here commits for real (a2kay-jvwc).
pytestmark = pytest.mark.real_git

scenarios("history")

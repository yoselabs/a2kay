"""The `attachments/` use cases, collected from their feature files (see README.md)."""

import pytest
from pytest_bdd import scenarios

# These scenarios run a2kay's own jobs from the package (ADR 0080); no other test server sees them.
pytestmark = pytest.mark.bundled_jobs

scenarios("attachments")

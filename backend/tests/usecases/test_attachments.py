"""The `attachments/` use cases, collected from their feature files (see README.md)."""

from pytest_bdd import scenarios

# Only a feature or scenario tagged `@bundled_jobs` runs a2kay's own jobs (ADR 0080): every bundled job is
# a child process on each scheduler tick, so a module-wide mark made each scenario here 10-30 s (a2kay-u2ik).

scenarios("attachments")

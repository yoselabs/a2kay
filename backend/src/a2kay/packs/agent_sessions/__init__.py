"""The agent-session archive pack (epic a2kay-7mxq, ADR 0096, ADR 0097).

A bundled, opt-in folder of the package: it finds the local agent sessions (Claude Code CLI, Claude Desktop code sessions,
the seed working tree of an earlier transcript repository), on this machine and on any machine folder listed under
``sources``, bundles each session snapshot into one ``tar.zst`` named by
its sha256, and puts it into an object store (an S3-compatible bucket or a directory). It never deletes or edits a source.

It imports shelf packages and the standard library only; nothing outside this folder imports it (the import contracts in
``pyproject.toml``). The job file in ``jobs/`` is the one entry point the job runtime discovers by path.
"""

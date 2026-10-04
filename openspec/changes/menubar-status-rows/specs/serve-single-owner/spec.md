## MODIFIED Requirements

### Requirement: A newer client refuses to attach to a stale server

Because the long-lived server can outlive a code change (`git pull`), a client SHALL compare
its own version against the server's advertised version (`serverInfo.version`) at attach time.
When the client is newer, it SHALL refuse to attach and SHALL direct the human to restart the
server, rather than silently running against old code or unilaterally killing a server that
other sessions are attached to. The version SHALL move only with a2kay's own source: its
orderable part counts the commits that change the `a2kay` package, and its sha names the last of
them, so a commit touching only docs, specs or the issue tracker leaves the version unchanged.

#### Scenario: Version skew is refused, not silently attached

- **GIVEN** a server running an older git sha than a newly attaching client
- **WHEN** the client performs the attach-time version handshake
- **THEN** it refuses to attach and reports the mismatch with a restart instruction

#### Scenario: A docs-only commit leaves the version alone

- **GIVEN** a checkout whose last commit changes no file under the `a2kay` package
- **WHEN** the build identity is read
- **THEN** it equals the identity at the commit before

# serve-owner-conflict-error

Self-healing owner daemon: supervisor auto-restarts a crashed serve child (backoff-capped), a LaunchAgent keeps the supervisor alive across login/reboot, and owner-conflict + version-skew are legible terminal states that never restart-loop — so many CC sessions never hit -32000 for a dead daemon.

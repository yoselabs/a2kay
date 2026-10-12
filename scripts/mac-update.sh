#!/usr/bin/env bash
# Bring the Mac's a2kay up to origin/main and restart its daemon: pull, reinstall, restart, check.
# Safe to run again and again. It changes nothing when the checkout is not clean, and it stops
# at the first step that fails, naming it. Usage: scripts/mac-update.sh
set -euo pipefail

step="start"
trap 'echo; echo "mac-update: FAILED at: $step" >&2' ERR
say() { step="$1"; echo "== $1"; }
fail() { echo "mac-update: FAILED at: $step -- $1" >&2; trap - ERR; exit 1; }

cd "$(dirname "$0")/.."
[ "$(uname -s)" = Darwin ] || fail "this is for macOS (the daemon is a LaunchAgent)"

say "check the checkout is clean"
[ "$(git branch --show-current)" = main ] || fail "on branch '$(git branch --show-current)', not main"
[ -z "$(git status --porcelain)" ] || { git status --short >&2; fail "uncommitted changes (above)"; }

say "fetch origin/main"
git fetch --quiet origin main
ahead=$(git rev-list --count origin/main..HEAD)
[ "$ahead" = 0 ] || { git log --oneline origin/main..HEAD >&2; fail "$ahead local commit(s) not on origin/main (above)"; }

say "fast-forward to origin/main"
git merge --quiet --ff-only origin/main
echo "at $(git log --oneline -1)"

say "reinstall a2kay"
uv tool install --quiet --reinstall --editable ".[desktop]"
a2kay="$(uv tool dir --bin)/a2kay"
[ -x "$a2kay" ] || fail "no a2kay at $a2kay after the install"

say "restart the daemon"
label="gui/$(id -u)/dev.a2kay.menubar"
launchctl print "$label" >/dev/null 2>&1 || fail "no login item $label -- install it: a2kay owner-login-item install --vault <vault>"
launchctl kickstart -k "$label"

say "wait for the server"
for _ in $(seq 1 60); do
    if out=$("$a2kay" status 2>&1); then
        echo "$out"
        echo "mac-update: OK"
        exit 0
    fi
    sleep 2
done
echo "$out" >&2
fail "the server did not come up within 120 s (last status above)"

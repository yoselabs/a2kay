#!/usr/bin/env bash
# Bring the Mac's a2kay up to origin/main and restart its daemon: pull, reinstall, restart, check.
# Safe to run again and again. It changes nothing when the checkout is not clean, and it stops
# at the first step that fails, naming it. Usage: tools/owner_install/update.sh
set -euo pipefail

step="start"
trap 'echo; echo "update.sh: FAILED at: $step" >&2' ERR
say() { step="$1"; echo "== $1"; }
fail() { echo "update.sh: FAILED at: $step -- $1" >&2; trap - ERR; exit 1; }

cd "$(dirname "$0")/../.."
[ "$(uname -s)" = Darwin ] || fail "this is for macOS (the daemon is a LaunchAgent)"

say "find the owner's vault"
# `a2kay status` and `migrate` read the vault from $A2KAY_VAULT, else the current folder: here the repo, which holds no format record.
# So the vault is named explicitly: $A2KAY_VAULT, else the login item's own setting in its launchd plist, never a guessed path.
vault="$(python3 tools/owner_install/owner_install.py vault)" || fail "no owner vault (above): set A2KAY_VAULT or install the login item"
echo "vault $vault"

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

say "reinstall a2kay at the versions uv.lock pins"
python3 tools/owner_install/owner_install.py install
a2kay="$(uv tool dir --bin)/a2kay"
[ -x "$a2kay" ] || fail "no a2kay at $a2kay after the install"

say "restart the daemon"
label="gui/$(id -u)/dev.a2kay.menubar"
launchctl print "$label" >/dev/null 2>&1 || fail "no login item $label -- install it: a2kay owner-login-item install --vault <vault>"
launchctl kickstart -k "$label"

expected="$(git log -1 --format=%h -- backend/src/a2kay backend/pyproject.toml backend/uv.lock frontend)"
say "wait for the restarted server (the old one may still answer first)"
for _ in $(seq 1 60); do
    # `status` exits 1 for a vault format or a lock it names, with the server up: that still counts as up, the checks below say which.
    out=$("$a2kay" status --vault "$vault" 2>&1) || true
    # Done when the server answers as the checkout's build; an old server still up (before launchd kills it) is waited out.
    if echo "$out" | grep -q "server up" && echo "$out" | grep -q "version .*g${expected}"; then
        break
    fi
    sleep 2
done
[ -n "${out:-}" ] && echo "$out"
echo "$out" | grep -q "server up" || fail "the server did not come up within 120 s (last status above)"

say "check the restarted server runs this checkout and a format the vault is in"
# `status` prints "(version 0.1.0+<count>.g<sha>)": the build the server loaded, which must be the checkout's commit
# (a server that kept running old code, or an old install launchd restarted, shows another sha). It also exits 1 and says
# so when the vault's format is not the one this a2kay reads (newer: update; older: `a2kay migrate`).
echo "$out" | grep -q "version .*g${expected}" || fail "the server reports another build than this checkout's ${expected}: $(echo "$out" | grep 'server up')"
echo "$out" | grep -q "^a2kay: environment matches uv.lock" || fail "the server's environment is not uv.lock's: $(echo "$out" | grep 'environment')"
echo "$out" | grep -q "^a2kay: vault format [0-9]*, this a2kay reads" || fail "status did not report the vault format"
echo "update.sh: OK"

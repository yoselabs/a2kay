#!/usr/bin/env bash
# Build a thin-launcher a2kay.app for the macOS menu bar (serve-owner-bridge §4).
#
# This is a DEV artifact, not an App Store build. The .app is a small launcher that
# shells out to your uv-managed a2kay checkout (the design's "option 1"): the heavy
# runtime is the checkout, the bundle is ~a few KB. It is ad-hoc signed (`codesign
# -s -`) — no Apple Developer account, no notarization. A recipient's one-time cost
# is right-click → Open (Gatekeeper's unsigned-app prompt), or:
#     xattr -dr com.apple.quarantine /Applications/a2kay.app
#
# The recipient needs the a2kay checkout + uv (the launcher runs `uv run` against
# A2KAY_PROJECT). A fully self-contained bundle is the deferred follow-on.
#
# Usage:
#   packaging/macos/build_app.sh [--project DIR] [--out DIR] [--dmg]
#   A2KAY_PROJECT env overrides the baked checkout path at RUN time.
set -euo pipefail

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VAULT="$PROJECT"   # which vault to serve; a .app launches with cwd=/, so this is baked
OUT="dist"
MAKE_DMG=0
while [ $# -gt 0 ]; do
  case "$1" in
    --project) PROJECT="$2"; shift 2 ;;
    --vault) VAULT="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --dmg) MAKE_DMG=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
VAULT="$(cd "$VAULT" && pwd)"   # absolutize; fail early if it does not exist

UV="$(command -v uv || true)"
[ -n "$UV" ] || { echo "uv not found on PATH — install uv first" >&2; exit 1; }

APP="$OUT/a2kay.app"
echo "building $APP  (project: $PROJECT, vault: $VAULT)"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# Info.plist — LSUIElement=1 makes it a menu-bar-only (agent) app: no Dock icon.
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>a2kay</string>
  <key>CFBundleDisplayName</key><string>a2kay</string>
  <key>CFBundleIdentifier</key><string>dev.a2kay.menubar</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>a2kay</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

# The launcher: shell out to the uv-managed checkout, pulling the desktop extra
# (rumps), and serve the baked vault. A .app starts with cwd=/, so we cd into the
# vault AND export A2KAY_VAULT (the app reads it). A2KAY_PROJECT / A2KAY_VAULT env
# override the baked paths so one .app can point elsewhere.
cat > "$APP/Contents/MacOS/a2kay" <<LAUNCHER
#!/bin/bash
export PATH="$(dirname "$UV"):/usr/local/bin:/opt/homebrew/bin:\$PATH"
PROJECT="\${A2KAY_PROJECT:-$PROJECT}"
export A2KAY_VAULT="\${A2KAY_VAULT:-$VAULT}"
cd "\$A2KAY_VAULT" || { echo "vault not found: \$A2KAY_VAULT" >&2; exit 1; }
exec uv run --project "\$PROJECT" --extra desktop python -m a2kay.menubar.app
LAUNCHER
chmod +x "$APP/Contents/MacOS/a2kay"

# Ad-hoc code signature (identity "-"): satisfies the loader; NOT notarized.
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP" && echo "ad-hoc signed OK"

if [ "$MAKE_DMG" = "1" ]; then
  DMG="$OUT/a2kay.dmg"
  echo "building $DMG"
  rm -f "$DMG"
  hdiutil create -volname a2kay -srcfolder "$APP" -ov -format UDZO "$DMG" >/dev/null
  echo "built $DMG"
fi

echo "done: $APP"

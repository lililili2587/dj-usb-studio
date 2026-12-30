#!/bin/zsh
set -e

TAG="${1:-v1.0.0}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"

rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

# 1. Refresh Web Edition (docs/)
zsh "$ROOT_DIR/scripts/build_web.sh"

# 2. Build universal native macOS .app (clean, no personal project_dir.txt baked in)
zsh "$ROOT_DIR/scripts/build_macos_app.sh" "$ROOT_DIR"
rm -f "$ROOT_DIR/DJ USB Studio.app/Contents/Resources/project_dir.txt"
codesign --force --deep --sign - "$ROOT_DIR/DJ USB Studio.app" >/dev/null 2>&1

# 3. Package macOS Release Zip (zero personal data / zero __pycache__)
MAC_STAGE="$DIST_DIR/DJ-USB-Studio-macOS"
mkdir -p "$MAC_STAGE"
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "$ROOT_DIR/backend" \
  "$ROOT_DIR/ui" \
  "$ROOT_DIR/macos" \
  "$ROOT_DIR/scripts" \
  "$ROOT_DIR/specs" \
  "$ROOT_DIR/launch.py" \
  "$ROOT_DIR/requirements.txt" \
  "$ROOT_DIR/README.md" \
  "$ROOT_DIR/LICENSE" \
  "$ROOT_DIR/Install-macOS.command" \
  "$ROOT_DIR/DJ USB Studio.app" \
  "$MAC_STAGE/"
(cd "$DIST_DIR" && zip -qry "DJ-USB-Studio-${TAG}-macOS.zip" "DJ-USB-Studio-macOS")

# 4. Package Windows Release Zip (zero personal data / zero __pycache__)
WIN_STAGE="$DIST_DIR/DJ-USB-Studio-Windows"
mkdir -p "$WIN_STAGE"
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
  "$ROOT_DIR/backend" \
  "$ROOT_DIR/ui" \
  "$ROOT_DIR/specs" \
  "$ROOT_DIR/launch.py" \
  "$ROOT_DIR/requirements.txt" \
  "$ROOT_DIR/README.md" \
  "$ROOT_DIR/LICENSE" \
  "$ROOT_DIR/DJ USB Studio.vbs" \
  "$ROOT_DIR/Install-Windows.bat" \
  "$WIN_STAGE/"
(cd "$DIST_DIR" && zip -qry "DJ-USB-Studio-${TAG}-Windows.zip" "DJ-USB-Studio-Windows")

ls -lh "$DIST_DIR"/*.zip

#!/bin/zsh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================================"
echo "  DJ USB Studio (Pioneer XDJ-RX3 Edition) — macOS Setup"
echo "========================================================"
echo ""

# 1. Check Python 3
PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
  echo "[ERROR] Python 3 not found. Please install via Homebrew: brew install python"
  exit 1
fi

# 2. Check FFmpeg
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[WARN] FFmpeg not found. Audio analysis & XDJ-RX3 transcoding require FFmpeg."
  if command -v brew >/dev/null 2>&1; then
    echo "       Installing FFmpeg via Homebrew..."
    brew install ffmpeg || true
  else
    echo "       Install later via: brew install ffmpeg"
  fi
fi

# 3. Create isolated venv & install requirements
if [ ! -x "$SCRIPT_DIR/.venv/bin/python3" ]; then
  echo "[1/3] Creating isolated Python virtual environment (.venv)..."
  "$PYTHON_BIN" -m venv "$SCRIPT_DIR/.venv"
fi

echo "[2/3] Installing Python dependencies..."
NO_PROXY="*" "$SCRIPT_DIR/.venv/bin/pip" install --upgrade pip >/dev/null 2>&1 || true
NO_PROXY="*" "$SCRIPT_DIR/.venv/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"

# 4. Build (if needed) & install native macOS .app into /Applications
echo "[3/3] Installing native DJ USB Studio.app to /Applications..."
if [ ! -d "$SCRIPT_DIR/DJ USB Studio.app" ]; then
  zsh "$SCRIPT_DIR/scripts/build_macos_app.sh" "$SCRIPT_DIR"
fi

# Write project pointer so /Applications/DJ USB Studio.app finds this folder + .venv reliably
echo "$SCRIPT_DIR" > "$SCRIPT_DIR/DJ USB Studio.app/Contents/Resources/project_dir.txt"
codesign --force --deep --sign - "$SCRIPT_DIR/DJ USB Studio.app" >/dev/null 2>&1 || true

ditto "$SCRIPT_DIR/DJ USB Studio.app" "/Applications/DJ USB Studio.app"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "/Applications/DJ USB Studio.app" >/dev/null 2>&1 || true

echo ""
echo "[DONE] Installation complete! Opening DJ USB Studio..."
open -a "/Applications/DJ USB Studio.app"

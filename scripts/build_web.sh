#!/bin/zsh
set -e

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DOCS_DIR="$ROOT_DIR/docs"

mkdir -p "$DOCS_DIR"
cp "$ROOT_DIR/ui/styles.css" "$DOCS_DIR/styles.css"
cp "$ROOT_DIR/ui/mixer.js" "$DOCS_DIR/mixer.js"
cp "$ROOT_DIR/ui/app.js" "$DOCS_DIR/app.js"

# Convert root-relative asset URLs to relative paths for GitHub Pages subpath hosting
# and load web-engine.js BEFORE mixer.js & app.js
python3 - "$ROOT_DIR/ui/index.html" "$DOCS_DIR/index.html" <<'PY'
import sys
from pathlib import Path

src = Path(sys.argv[1]).read_text("utf-8")
out = src.replace('href="/styles.css"', 'href="./styles.css"')
out = out.replace(
    '<script src="/mixer.js"></script>\n  <script src="/app.js"></script>',
    '<script src="./web-engine.js"></script>\n  <script src="./mixer.js"></script>\n  <script src="./app.js"></script>',
)
Path(sys.argv[2]).write_text(out, "utf-8")
PY

touch "$DOCS_DIR/.nojekyll"
echo "Built GitHub Pages Web Edition in: $DOCS_DIR"

#!/bin/zsh
set -e

ROOT_DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
APP_DIR="$ROOT_DIR/DJ USB Studio.app"

mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cat > "$APP_DIR/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>DJ USB Studio</string>
  <key>CFBundleDisplayName</key>
  <string>DJ USB Studio</string>
  <key>CFBundleIdentifier</key>
  <string>com.djusbstudio.app</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>dj-usb-studio-launcher</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>LSUIElement</key>
  <false/>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

if [ -f "$ROOT_DIR/macos/AppIcon.icns" ]; then
  cp "$ROOT_DIR/macos/AppIcon.icns" "$APP_DIR/Contents/Resources/AppIcon.icns"
fi

echo "Compiling native macOS Swift WKWebView host..."
swiftc -O -framework Cocoa -framework WebKit \
  "$ROOT_DIR/macos/NativeHost.swift" \
  -o "$APP_DIR/Contents/MacOS/dj-usb-studio-launcher"

codesign --force --deep --sign - "$APP_DIR"
echo "Built native app bundle: $APP_DIR"

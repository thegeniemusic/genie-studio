#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/GMixStudio.app"
ICONSET="/tmp/GMixStudio.iconset"

mkdir -p "$ROOT/zig-out/bin"

echo "1/4 Compiling native macOS Cocoa/WebKit host..."
clang -c -fobjc-arc -O2 "$ROOT/src/mac_window.m" -o "$ROOT/zig-out/mac_window.o"

echo "2/4 Compiling Zig 0.17.1 core + embedded UI..."
ZIG_GLOBAL_CACHE_DIR="${ZIG_GLOBAL_CACHE_DIR:-/tmp/zig-cache}" \
zig build-exe "$ROOT/src/main.zig" "$ROOT/zig-out/mac_window.o" \
  -O ReleaseSafe -lc \
  -framework Cocoa -framework WebKit -framework Foundation \
  -femit-bin="$ROOT/zig-out/bin/GMixStudio"

echo "3/4 Generating Genie-branded macOS app icon..."
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
ICON_SRC="$ROOT/assets/genie_app_icon_1024.png"

if [ -f "$ICON_SRC" ] && command -v magick >/dev/null 2>&1; then
  for sz in 16 32 128 256 512; do
    magick "$ICON_SRC" -resize ${sz}x${sz} "PNG32:$ICONSET/icon_${sz}x${sz}.png"
    sz2=$((sz * 2))
    magick "$ICON_SRC" -resize ${sz2}x${sz2} "PNG32:$ICONSET/icon_${sz}x${sz}@2x.png"
  done
  iconutil -c icns "$ICONSET" -o /tmp/GMixStudio.icns || true
elif [ -f "$ICON_SRC" ]; then
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$ICON_SRC" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    sips -z "$sz2" "$sz2" "$ICON_SRC" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o /tmp/GMixStudio.icns || true
fi

echo "4/4 Assembling GMixStudio.app bundle..."
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$ROOT/zig-out/bin/GMixStudio" "$APP/Contents/MacOS/GMixStudio"
chmod +x "$APP/Contents/MacOS/GMixStudio"
[ -f /tmp/GMixStudio.icns ] && cp /tmp/GMixStudio.icns "$APP/Contents/Resources/GMixStudio.icns"

cat > "$APP/Contents/Info.plist" << 'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>GMix Studio</string>
  <key>CFBundleDisplayName</key>
  <string>GMix Studio</string>
  <key>CFBundleIdentifier</key>
  <string>com.thegeniemusic.gmixstudio</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>GMixStudio</string>
  <key>CFBundleIconFile</key>
  <string>GMixStudio</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

echo "✅ Built: $APP"
ls -lh "$APP/Contents/MacOS/GMixStudio"

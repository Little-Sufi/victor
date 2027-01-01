#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="$ROOT_DIR/dist/macos"
APP_DIR="$OUT_DIR/VICTOR.app"
CONTENTS_DIR="$APP_DIR/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"

rm -rf "$APP_DIR"
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR"

for item in main.py requirements.txt core interface services skills config; do
  if [ -e "$ROOT_DIR/$item" ]; then
    cp -r "$ROOT_DIR/$item" "$RESOURCES_DIR/"
  fi
done
find "$RESOURCES_DIR" -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name "node_modules" \) -exec rm -rf {} + 2>/dev/null || true

cat > "$CONTENTS_DIR/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>VICTOR</string>
  <key>CFBundleDisplayName</key><string>VICTOR AI</string>
  <key>CFBundleIdentifier</key><string>com.victor.assistant</string>
  <key>CFBundleVersion</key><string>5.3.0</string>
  <key>CFBundleShortVersionString</key><string>5.3.0</string>
  <key>CFBundleExecutable</key><string>victor</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSMicrophoneUsageDescription</key><string>VICTOR uses the microphone for real-time voice interaction.</string>
  <key>NSCameraUsageDescription</key><string>VICTOR uses the camera only when camera monitoring is enabled.</string>
  <key>NSScreenCaptureUsageDescription</key><string>VICTOR observes your screen to assist with desktop automation.</string>
  <key>NSAppleEventsUsageDescription</key><string>VICTOR coordinates authorized macOS app automation.</string>
</dict>
</plist>
EOF

cat > "$MACOS_DIR/victor" << 'EOF'
#!/usr/bin/env bash
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="$(cd "$HERE/../Resources" && pwd)"
PY_EXEC="${VICTOR_PYTHON:-$HOME/.victor_venv/bin/python3}"
if [ ! -x "$PY_EXEC" ]; then
  PY_EXEC="$(command -v python3)"
fi
export PYTHONPATH="$APP_ROOT:${PYTHONPATH:-}"
exec "$PY_EXEC" "$APP_ROOT/main.py" "$@"
EOF
chmod +x "$MACOS_DIR/victor"

(cd "$OUT_DIR" && rm -f VICTOR-macos.zip && zip -rq VICTOR-macos.zip VICTOR.app)
echo "[OK] macOS app bundle staged at $APP_DIR and zipped at $OUT_DIR/VICTOR-macos.zip"

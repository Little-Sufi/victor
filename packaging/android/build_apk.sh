#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SDK_ROOT="${ANDROID_HOME:-$HOME/.local/android-sdk}"
PLATFORM_JAR="$SDK_ROOT/platforms/android-35/android.jar"
BUILD_TOOLS="$SDK_ROOT/build-tools/35.0.0"
PY_BIN="${VICTOR_PYTHON:-$HOME/.victor_venv/bin/python}"
if [ ! -x "$PY_BIN" ]; then
  PY_BIN="$(command -v python3)"
fi

AAPT2="$BUILD_TOOLS/aapt2"
D8="$BUILD_TOOLS/d8"
ZIPALIGN="$BUILD_TOOLS/zipalign"
APKSIGNER="$BUILD_TOOLS/apksigner"

APP_DIR="$REPO_ROOT/packaging/android/VictorCompanion/app"
SRC_MAIN="$APP_DIR/src/main"
RES_DIR="$SRC_MAIN/res"
ASSETS_WEB="$SRC_MAIN/assets/web"
JAVA_DIR="$SRC_MAIN/java"
MANIFEST="$SRC_MAIN/AndroidManifest.xml"
ICON_SRC="$REPO_ROOT/interface/web/assets/victor_icon.png"
WEB_DIST="$REPO_ROOT/interface/web/dist"

OUT_DIR="$REPO_ROOT/dist/android"
BUILD_TMP="/tmp/victor_apk_build_$$"
KEYSTORE="${VICTOR_KEYSTORE_PATH:-$HOME/.config/victor/victor_android.keystore}"
KS_PASS="${VICTOR_KEYSTORE_PASSWORD:-}"
KEY_PASS="${VICTOR_KEY_PASSWORD:-$KS_PASS}"
KEY_ALIAS="${VICTOR_KEY_ALIAS:-victor}"

if [ -z "$KS_PASS" ]; then
  echo "Missing VICTOR_KEYSTORE_PASSWORD env var (refusing hardcoded signing password)." >&2
  exit 1
fi

for bin in "$AAPT2" "$D8" "$ZIPALIGN" "$APKSIGNER"; do
  if [ ! -x "$bin" ]; then
    echo "Missing Android SDK build tool: $bin" >&2
    exit 1
  fi
done
if [ ! -f "$PLATFORM_JAR" ]; then
  echo "Missing Android platform jar: $PLATFORM_JAR" >&2
  exit 1
fi

rm -rf "$BUILD_TMP"
mkdir -p "$BUILD_TMP/res_compiled" "$BUILD_TMP/gen" "$BUILD_TMP/classes" "$BUILD_TMP/dex" "$OUT_DIR" "$(dirname "$KEYSTORE")"

echo "[1/7] Generating multi-density launcher icons & staging companion HUD assets..."
if [ -f "$ICON_SRC" ]; then
  "$PY_BIN" - "$ICON_SRC" "$RES_DIR" <<'PYEOF'
import sys
from pathlib import Path
from PIL import Image

icon_src = Path(sys.argv[1])
res_dir = Path(sys.argv[2])
sizes = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
img = Image.open(icon_src).convert("RGBA")
for folder, px in sizes.items():
    out_dir = res_dir / folder
    out_dir.mkdir(parents=True, exist_ok=True)
    img.resize((px, px), Image.Resampling.LANCZOS).save(out_dir / "ic_launcher.png")
PYEOF
fi

rm -rf "$RES_DIR/drawable/victor_icon.png"
mkdir -p "$ASSETS_WEB" "$ASSETS_WEB/assets" "$ASSETS_WEB/skills"
for f in victor_shell.css aurora_orb.js orb.js cockpit.css app.js gestures.js LICENSE.ultron-orb.txt; do
  if [ -f "$WEB_DIST/$f" ]; then
    cp "$WEB_DIST/$f" "$ASSETS_WEB/$f"
  fi
done
if [ -f "$REPO_ROOT/docs/index.html" ]; then
  cp "$REPO_ROOT/docs/index.html" "$ASSETS_WEB/memory_city.html"
fi
if [ -d "$REPO_ROOT/docs/assets" ]; then
  cp -r "$REPO_ROOT/docs/assets/." "$ASSETS_WEB/assets/"
fi
if [ -d "$REPO_ROOT/skills" ]; then
  find "$REPO_ROOT/skills" -maxdepth 1 -type f \( -name "*.md" -o -name "*.py" \) -exec cp {} "$ASSETS_WEB/skills/" \;
fi
if [ -f "$ICON_SRC" ]; then
  cp "$ICON_SRC" "$ASSETS_WEB/victor_icon.png"
fi
sed 's|qrc:///qtwebchannel/qwebchannel.js|./android_bridge.js|g' "$WEB_DIST/index.html" > "$ASSETS_WEB/index.html"

echo "[2/7] Compiling Android resources with aapt2..."
"$AAPT2" compile --dir "$RES_DIR" -o "$BUILD_TMP/res_compiled/resources.zip"

echo "[3/7] Linking resources, assets & generating R.java..."
"$AAPT2" link \
  -o "$BUILD_TMP/unaligned.apk" \
  -I "$PLATFORM_JAR" \
  --manifest "$MANIFEST" \
  -R "$BUILD_TMP/res_compiled/resources.zip" \
  -A "$SRC_MAIN/assets" \
  --min-sdk-version 26 \
  --target-sdk-version 34 \
  --java "$BUILD_TMP/gen" \
  --auto-add-overlay

echo "[4/7] Compiling Java sources against Android API 35..."
mapfile -t JAVA_FILES < <(find "$JAVA_DIR" "$BUILD_TMP/gen" -name "*.java" | sort)
javac \
  --release 17 \
  -classpath "$PLATFORM_JAR" \
  -d "$BUILD_TMP/classes" \
  "${JAVA_FILES[@]}"

echo "[5/7] Converting bytecode to classes.dex via d8..."
mapfile -t CLASS_FILES < <(find "$BUILD_TMP/classes" -name "*.class" | sort)
"$D8" \
  --release \
  --min-api 26 \
  --lib "$PLATFORM_JAR" \
  --output "$BUILD_TMP/dex" \
  "${CLASS_FILES[@]}"

echo "[6/7] Packaging classes.dex & running 4-byte zipalign..."
cp "$BUILD_TMP/dex/classes.dex" "$BUILD_TMP/classes.dex"
(cd "$BUILD_TMP" && zip -q -j "$BUILD_TMP/unaligned.apk" "$BUILD_TMP/classes.dex")
"$ZIPALIGN" -f -p 4 "$BUILD_TMP/unaligned.apk" "$BUILD_TMP/aligned.apk"

echo "[7/7] Signing (v1 + v2 + v3) & verifying APK..."
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -v \
    -keystore "$KEYSTORE" \
    -storepass "$KS_PASS" \
    -keypass "$KEY_PASS" \
    -alias "$KEY_ALIAS" \
    -keyalg RSA \
    -keysize 2048 \
    -validity 10000 \
    -dname "CN=VICTOR AI, OU=Mobile, O=VICTOR, L=Local, ST=NA, C=US" >/dev/null 2>&1
fi

FINAL_APK="$OUT_DIR/victor-assistant.apk"
"$APKSIGNER" sign \
  --min-sdk-version 21 \
  --v1-signing-enabled true \
  --v2-signing-enabled true \
  --v3-signing-enabled true \
  --ks "$KEYSTORE" \
  --ks-pass "pass:$KS_PASS" \
  --key-pass "pass:$KEY_PASS" \
  --ks-key-alias "$KEY_ALIAS" \
  --out "$FINAL_APK" \
  "$BUILD_TMP/aligned.apk"

"$ZIPALIGN" -c 4 "$FINAL_APK"
"$APKSIGNER" verify --verbose "$FINAL_APK"
rm -rf "$BUILD_TMP"
ls -lh "$FINAL_APK"

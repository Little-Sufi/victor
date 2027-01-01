#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PKG_NAME="victor-assistant"
VERSION="${VICTOR_VERSION:-5.4.0}"
ARCH="amd64"
BUILD_ROOT="/tmp/${PKG_NAME}_${VERSION}_${ARCH}"
OUT_DIR="$ROOT_DIR/dist/linux"
OUT_DEB="$OUT_DIR/victor_${VERSION}_${ARCH}.deb"

rm -rf "$BUILD_ROOT"
mkdir -p "$OUT_DIR" "$BUILD_ROOT/DEBIAN" "$BUILD_ROOT/opt/victor" "$BUILD_ROOT/usr/local/bin" "$BUILD_ROOT/usr/share/applications" "$BUILD_ROOT/usr/share/icons/hicolor/512x512/apps"

for item in main.py requirements.txt requirements-voice.txt core interface services skills config scripts; do
    if [ -e "$ROOT_DIR/$item" ]; then
        cp -r "$ROOT_DIR/$item" "$BUILD_ROOT/opt/victor/"
    fi
done
find "$BUILD_ROOT" -type d \( -name "__pycache__" -o -name ".pytest_cache" -o -name "node_modules" \) -exec rm -rf {} + 2>/dev/null || true

cat > "$BUILD_ROOT/usr/local/bin/victor" << 'EOF'
#!/usr/bin/env bash
set -e
APP_ROOT="/opt/victor"
export PYTHONPATH="$APP_ROOT:${PYTHONPATH:-}"
if [ -x "$APP_ROOT/.venv/bin/python3" ]; then
    PY="$APP_ROOT/.venv/bin/python3"
elif [ -x "$HOME/.victor_venv/bin/python" ]; then
    PY="$HOME/.victor_venv/bin/python"
else
    PY="$(command -v python3)"
fi
exec "$PY" "$APP_ROOT/main.py" "$@"
EOF
chmod 755 "$BUILD_ROOT/usr/local/bin/victor"

if [ -f "$ROOT_DIR/interface/web/assets/victor_icon.png" ]; then
    install -m 644 "$ROOT_DIR/interface/web/assets/victor_icon.png" "$BUILD_ROOT/usr/share/icons/hicolor/512x512/apps/victor.png"
fi

cat > "$BUILD_ROOT/usr/share/applications/victor-ai.desktop" << 'EOF'
[Desktop Entry]
Name=VICTOR AI
Comment=Virtual Intelligence Created to Outsmart Reality
Exec=victor --cockpit
Icon=victor
Terminal=false
Type=Application
Categories=Utility;Development;Security;
StartupWMClass=victor
EOF

cat > "$BUILD_ROOT/DEBIAN/control" << EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Provides: victor
Depends: python3 (>= 3.10), python3-venv, python3-pip
Maintainer: Little-Sufi
Description: VICTOR - Virtual Intelligence Created to Outsmart Reality
 Borderless autonomous desktop AI companion, cross-platform controller,
 defensive security assistant, and multi-domain skill hub.
EOF

cat > "$BUILD_ROOT/DEBIAN/postinst" << 'EOF'
#!/usr/bin/env bash
set -e
if command -v python3 >/dev/null 2>&1 && [ -f /opt/victor/requirements.txt ]; then
    python3 -m venv /opt/victor/.venv || true
    if [ -x /opt/victor/.venv/bin/pip ]; then
        /opt/victor/.venv/bin/pip install --upgrade pip --quiet || true
        /opt/victor/.venv/bin/pip install -r /opt/victor/requirements.txt --quiet || true
    fi
fi
update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
echo "[VICTOR v${VERSION}] Installed! Run 'victor' for GUI, 'victor --cli' for CLI, or 'victor --pair' for Mobile pairing code."
EOF
chmod 755 "$BUILD_ROOT/DEBIAN/postinst"

dpkg-deb --build "$BUILD_ROOT" "$OUT_DEB"
rm -rf "$BUILD_ROOT"
echo "Built: $OUT_DEB"

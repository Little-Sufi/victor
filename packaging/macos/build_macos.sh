#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="$ROOT_DIR/dist/macos"
mkdir -p "$OUT_DIR"

cat > "$OUT_DIR/victor-mac.sh" << 'EOF'
#!/usr/bin/env bash
set -e
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="${VICTOR_ROOT:-$(cd "$HERE/../.." && pwd)}"
export PYTHONPATH="$APP_ROOT:${PYTHONPATH:-}"
exec python3 "$APP_ROOT/main.py" "$@"
EOF
chmod +x "$OUT_DIR/victor-mac.sh"
echo "[OK] macOS launcher staged at $OUT_DIR/victor-mac.sh"

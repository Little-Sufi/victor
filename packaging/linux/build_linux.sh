#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIST_DIR="$ROOT_DIR/dist/linux"
mkdir -p "$DIST_DIR"

PYTHON_BIN="${VICTOR_PYTHON:-$HOME/.victor_venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python3)"
fi

echo "[Build] Staging Linux distribution into $DIST_DIR ..."
cat > "$DIST_DIR/victor" <<'LAUNCHER'
#!/usr/bin/env bash
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ROOT="${VICTOR_ROOT:-$HOME/victor}"
if [ -d "$HERE/app" ]; then APP_ROOT="$HERE/app"; fi
PY_EXEC="${VICTOR_PYTHON:-$HOME/.victor_venv/bin/python}"
if [ ! -x "$PY_EXEC" ]; then PY_EXEC="$(command -v python3)"; fi
export PYTHONPATH="$APP_ROOT:${PYTHONPATH:-}"
exec "$PY_EXEC" "$APP_ROOT/main.py" "$@"
LAUNCHER
chmod +x "$DIST_DIR/victor"

echo "[OK] Linux launcher staged at $DIST_DIR/victor"

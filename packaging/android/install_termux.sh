#!/data/data/com.termux/files/usr/bin/bash
# VICTOR Sovereign Autonomous Core - Android (Termux) Installer
set -euo pipefail

echo "[VICTOR Android] Installing system packages..."
pkg update -y && pkg install -y python git clang libffi openssl

REPO_DIR="${HOME}/victor"
if [ ! -d "$REPO_DIR" ]; then
  echo "[VICTOR Android] Ensure Victor repository is cloned/copied to $REPO_DIR"
  exit 1
fi

cd "$REPO_DIR"
python -m pip install --upgrade pip
python -m pip install google-genai psutil mcp python-dotenv

mkdir -p "$HOME/.config/victor"
echo "[VICTOR Android] Launch headless free-will autonomous daemon with:"
echo "  python $REPO_DIR/main.py --headless"
echo "[VICTOR Android] Or start the PC/Mobile MCP server directly:"
echo "  python $REPO_DIR/main.py --mcp-server pc-manager"

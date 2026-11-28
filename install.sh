#!/bin/bash
# ========================================================
#  VICTOR Installation Script for Linux & macOS
#  Creator: Little-Sufi
#  VICTOR: Virtual Intelligence Created To Outsmart Reality
# ========================================================
set -e

echo "=========================================="
echo "  VICTOR AI Installation Script (Linux)   "
echo "=========================================="
echo ""

# 1. Check Python
if ! command -v python3 &> /dev/null; then
    echo "[ERROR] Python 3.10+ is required but was not found."
    echo "Please install python3 and python3-venv (e.g., sudo apt install python3 python3-venv)"
    exit 1
fi

PYTHON_VERSION=$(python3 --version 2>&1)
echo "[OK] Python detected: $PYTHON_VERSION"

# 2. Check Node.js
if command -v node &> /dev/null; then
    NODE_VERSION=$(node --version 2>&1)
    echo "[OK] Node.js detected: $NODE_VERSION"
else
    echo "[WARN] Node.js not detected. Some npm automation modules may be limited."
fi

# 3. Install system dependencies if apt/pacman/dnf available
echo ""
echo "Checking system audio & screen capture dependencies..."
if command -v apt-get &> /dev/null; then
    echo "Installing system packages via apt..."
    sudo apt-get update -qq || true
    sudo apt-get install -y -qq \
        portaudio19-dev \
        libasound2-dev \
        ffmpeg \
        wmctrl \
        xclip \
        libxcb-cursor0 \
        libgl1-mesa-glx || true
elif command -v pacman &> /dev/null; then
    echo "Installing system packages via pacman..."
    sudo pacman -S --noconfirm portaudio ffmpeg wmctrl xclip || true
elif command -v dnf &> /dev/null; then
    echo "Installing system packages via dnf..."
    sudo dnf install -y portaudio-devel ffmpeg wmctrl xclip || true
fi

# 4. Create Virtual Environment
echo ""
if [ ! -d ".venv" ]; then
    echo "Creating Python virtual environment (.venv)..."
    python3 -m venv .venv
fi
echo "[OK] Virtual environment ready."

# 5. Install Python Dependencies
echo ""
echo "Installing Python dependencies from requirements.txt..."
./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -r requirements.txt

# 6. Install Node.js Dependencies
if [ -f "package.json" ] && command -v npm &> /dev/null; then
    echo ""
    echo "Installing Node.js dependencies..."
    npm install --no-audit --prefer-offline 2>/dev/null || true
    echo "[OK] Node modules installed."
fi
if [ -f "interface/web/package.json" ] && command -v npm &> /dev/null; then
    echo ""
    echo "Installing WebGL HUD dependencies..."
    (cd interface/web && npm install --no-audit --prefer-offline 2>/dev/null) || true
    echo "[OK] WebGL HUD dependencies installed."
fi

# 7. Setup .env
echo ""
if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        cp .env.example .env
        echo "[IMPORTANT] Created '.env' from '.env.example'!"
        echo "Please open '.env' and add your GEMINI_API_KEY from:"
        echo "  https://aistudio.google.com/app/apikey"
    fi
else
    echo "[OK] '.env' configuration file is already present."
fi

# 8. Create directories
mkdir -p notes tasks config

chmod +x main.py || true

# 9. Configure Native Kali Linux Application Integration
echo ""
echo "Configuring VICTOR as a native Kali Linux Desktop Application..."
mkdir -p "$HOME/.local/bin"
mkdir -p "$HOME/.local/share/applications"
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/512x512/apps"
mkdir -p "$HOME/.local/share/icons/hicolor/256x256/apps"
mkdir -p "$HOME/.local/share/icons"
mkdir -p "$HOME/.local/share/pixmaps"

# Install binary wrapper
cat << 'EOF' > "$HOME/.local/bin/victor"
#!/bin/bash
VICTOR_DIR="$HOME/victor"
VENV_PY="$HOME/.victor_venv/bin/python"
if [ ! -f "$VENV_PY" ]; then
    VENV_PY="$VICTOR_DIR/.venv/bin/python"
fi

if [ ! -f "$VENV_PY" ]; then
    echo "[Error] VICTOR virtual environment not found at $VENV_PY"
    exit 1
fi

export DISPLAY="${DISPLAY:-:0}"
if [ -z "$QT_QPA_PLATFORM" ] && [ "$XDG_SESSION_TYPE" = "wayland" ]; then
    export QT_QPA_PLATFORM="xcb;wayland"
fi
export GDK_BACKEND="x11,wayland"
export PYTHONPATH="$VICTOR_DIR:$PYTHONPATH"

cd "$VICTOR_DIR"
exec "$VENV_PY" "$VICTOR_DIR/main.py" "$@"
EOF
chmod +x "$HOME/.local/bin/victor"

# Copy icons
if [ -f "interface/web/assets/victor_icon.png" ]; then
    cp interface/web/assets/victor_icon.png "$HOME/.local/share/icons/hicolor/512x512/apps/victor.png"
    cp interface/web/assets/victor_icon.png "$HOME/.local/share/icons/hicolor/256x256/apps/victor.png"
    cp interface/web/assets/victor_icon.png "$HOME/.local/share/icons/victor.png"
    cp interface/web/assets/victor_icon.png "$HOME/.local/share/pixmaps/victor.png"
fi
if [ -f "interface/web/assets/victor_icon.svg" ]; then
    cp interface/web/assets/victor_icon.svg "$HOME/.local/share/icons/hicolor/scalable/apps/victor.svg"
fi

# Copy Desktop entry
if [ -f "scripts/victor.desktop" ]; then
    cp scripts/victor.desktop "$HOME/.local/share/applications/victor.desktop"
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
fi

echo ""
echo "=========================================="
echo "  Installation Completed Successfully!    "
echo "=========================================="
echo ""
echo "VICTOR is installed as a native Kali Linux Desktop Application!"
echo "- Launch from Kali Application Menu -> VICTOR AI"
echo "- Or press <Super>v anywhere on the desktop to summon VICTOR instantly"
echo "- Or run command: victor (or victor --cockpit)"
echo ""

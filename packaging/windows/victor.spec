# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for standalone frozen Windows victor.exe."""

import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

hiddenimports = (
    collect_submodules("core", on_error="ignore")
    + collect_submodules("interface", on_error="ignore")
    + collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"), on_error="ignore")
    + collect_submodules("google.genai", on_error="ignore")
    + [
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebChannel",
        "psutil",
        "pyautogui",
        "cv2",
        "numpy",
        "sounddevice",
        "dotenv",
    ]
)

datas = []
for rel in (
    os.path.join("interface", "web"),
    "config",
    "notes",
    "services",
    "skills",
):
    full = os.path.join(ROOT, rel)
    if os.path.exists(full):
        datas.append((full, rel))

icon_file = os.path.join(ROOT, "interface", "web", "assets", "victor_icon.ico")
if not os.path.exists(icon_file):
    icon_file = None

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "mcp.cli"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="victor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)

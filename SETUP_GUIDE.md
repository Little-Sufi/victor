# VICTOR Setup Guide — Desktop & Android Installation

**Creator:** [Little-Sufi](https://github.com/Little-Sufi)  
**Project:** **VICTOR** (*Virtual Intelligence Created to Outsmart Reality*)  
**Latest Release:** `v5.1.0`

Complete setup instructions for **Windows 10/11**, **Linux**, **macOS**, and **Android 8.0+**.

---

## 📋 Desktop Requirements

* **Python:** 3.10 – 3.13
* **Node.js:** v18+ (v22 recommended)
* **Audio:** Microphone and speakers/headphones (optional webcam for live vision)
* **AI Provider:** Gemini API key ([Google AI Studio](https://aistudio.google.com/app/apikey)), OpenAI/Groq/OpenRouter key, or local/LAN **Ollama**

---

## 🪟 Windows Setup (10 / 11)

```powershell
git clone https://github.com/Little-Sufi/victor.git
cd victor
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Edit `.env` (or save your key directly inside the Dashboard Settings tab, written with restricted file permissions):

```env
GEMINI_API_KEY=your_gemini_api_key_here
VICTOR_VOICE=Charon
```

Launch with `.\start.bat`.

---

## 🐧 Linux Setup (Ubuntu / Debian / Fedora / Arch)

```bash
git clone https://github.com/Little-Sufi/victor.git
cd victor
chmod +x install.sh
./install.sh
cp .env.example .env
# Add GEMINI_API_KEY or configure Ollama in .env
./.venv/bin/python main.py
```

Ensure your user belongs to the `audio` group if microphone capture is silent:

```bash
sudo usermod -aG audio "$USER"
```

---

## 🍎 macOS Setup

```bash
git clone https://github.com/Little-Sufi/victor.git
cd victor
chmod +x packaging/macos/build_macos.sh
./packaging/macos/build_macos.sh
```

Grant **Microphone**, **Accessibility**, and **Screen Recording** permissions in macOS System Settings when prompted so voice, UI grounding, and screen vision operate normally.

---

## 📱 Android Companion Setup (`v5.1.0`, `versionCode 6`)

### Option A: Install the Signed APK
Download `victor-assistant.apk` from [GitHub Releases](https://github.com/Little-Sufi/victor/releases/tag/v5.1.0) and install it on Android 8.0+.  
*(If upgrading from `v5.0.0`, uninstall the old APK once first because `v5.1.0` uses a new signing keystore.)*

### Option B: Build & Sign from Source
Requires Android SDK (`platforms/android-35`, `build-tools/35.0.0`), JDK 17, Python 3 + Pillow, and `zip`:

```bash
export ANDROID_HOME=/path/to/android-sdk
export VICTOR_KEYSTORE_PASSWORD="choose-a-strong-password"
./packaging/android/build_apk.sh
# Output: dist/android/victor-assistant.apk (signed with v2 + v3 schemes)
```

*(Never hardcode or commit `VICTOR_KEYSTORE_PASSWORD` or `.keystore` files. For CI auto-signing, store it in GitHub → Settings → Secrets and variables → Actions.)*

### First-Launch Android Setup Checklist
1. Open **SETUP → Configure AI Provider** and add a **Gemini**, **Groq**, or **OpenAI** key (or LAN **Ollama** URL for text chat). Gemini/Groq/OpenAI also power VICTOR's in-app `AudioRecord` voice transcription — **no Google voice search popup is ever launched**.
2. Open **SETUP → System Access Checklist** and toggle the switches you want:
   * **Display over other apps** — enables the animated **Top-Middle Wave & Orb Capsule** with inline dropdown (`VOICE`, `FULL ORB`, `DASH`, `LOCK / UNLOCK`, `CENTER`, `AUTO ON / OFF`, `HIDE`).
   * **Accessibility (VICTOR System Automation)** — enables cross-app taps, long-press, typing, Enter, swipes, screen reading, split screen, and `open <app> and search/type` macros.
   * **Notification Listener** — enables real-time notification auto-triage, OTP/2FA protection, prompt-injection quarantine, and auto-generated reply drafts.
   * **Do Not Disturb & Modify System Settings** — enables direct DND, ringer modes, and screen brightness percentage control.
   * **Unrestricted Background (Battery Optimization)** — prevents Android from killing the Top-Middle Orb or Autonomous Mobile Task Manager.
   * **Default Digital Assistant** — launches VICTOR on assistant gestures instead of Google.
3. Optional: pair with desktop VICTOR via **SETUP → Pair with PC VICTOR** using your PC's 6-digit pairing code.

---

## 🧩 MCP Servers & 38 Built-In Plugins

Open the **Plugins** button in the desktop Mini Orb pill or Dashboard to:
* Enable/disable any of the **38 built-in plugins** or add custom plugins.
* Set per-plugin response policy (`draft` / `auto_safe` / etc.) — prompt-injection attempts are quarantined automatically.
* Install from **8 MCP preset templates** or configure custom stdio/HTTP MCP servers.

---

## 🎙️ Voice Personas & Local DSP

VICTOR uses supported provider voices (`Charon` / `Fenrir`) with speech direction and local real-time DSP (`metallic_bass`, `deep_bass`, `radio`), not custom proprietary recordings:
* `"Switch voice to Optimus Prime"` (`Charon` + `metallic_bass`, default)
* `"Switch voice to Megatron"` (`Fenrir` + `metallic_bass`)
* `"Switch voice to Ultron"` (`Fenrir` + `radio`)
* `"Switch voice to Victor"` (`Fenrir` + `none`)

Offline desktop fallbacks: Kokoro-82M (`KOKORO_MODEL`), Piper ONNX (`PIPER_MODEL`), Windows SAPI, macOS `say`, and Linux `spd-say`/`espeak-ng`.

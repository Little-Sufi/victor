<p align="center">
  <img src="docs/assets/victor-banner.svg" alt="VICTOR — Virtual Intelligence Created to Outsmart Reality" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/Little-Sufi/victor/releases/tag/v5.1.0"><img src="https://img.shields.io/badge/Release-v5.1.0-0ea5e9?style=flat-square" alt="Release v5.1.0" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Android-10b981?style=flat-square" alt="Platforms" />
  <img src="https://img.shields.io/badge/Plugins%20%26%20MCP-38%20Plugins%20%C2%B7%208%20MCP%20Presets-22d3ee?style=flat-square" alt="38 Plugins & 8 MCP Presets" />
  <img src="https://img.shields.io/badge/Voice-Local%20DSP%20%2B%20Gemini%20Live-38bdf8?style=flat-square" alt="Local DSP Voice" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-64748b?style=flat-square" alt="MIT License" /></a>
</p>

<p align="center">
  <strong>Created by <a href="https://github.com/Little-Sufi">Little-Sufi</a></strong> ·
  <a href="https://little-sufi.github.io/victor/">Live Site &amp; 3D Memory City</a> ·
  <a href="SETUP_GUIDE.md">Setup Guide</a> ·
  <a href="wiki/Home.md">Wiki Docs</a> ·
  <a href="https://github.com/Little-Sufi/victor/releases/tag/v5.1.0">Releases</a>
</p>

---

**VICTOR** (*Virtual Intelligence Created to Outsmart Reality*) is a cross-platform autonomous AI companion, system operator, and cybersecurity assistant built for **Windows, Linux, macOS, and Android**.

It combines a real-time full-duplex audio/vision core (`core/live/*`), a **3-mode Arc-Aurora Orb desktop shell**, an **Android companion app** with an animated **top-middle wave/orb capsule**, **38 built-in app plugins + MCP Hub**, **background autonomous monitoring & triage**, and a **two-tier safety architecture** that runs everyday work smoothly while gating high-risk operations.

---

## ✨ What's New in v5.1.0

* **Desktop Companion (3 Seamless Modes):**
  * **Mini Orb Capsule:** Compact floating bar with a live Arc-Aurora Orb and drop-down quick controls (theme, speed, focus, window mode, always-on-top, hide).
  * **Big Orb Studio:** Dedicated `244×244` graphical orb window for voice interaction and visual previewing.
  * **Full Dashboard:** Chat, Autonomous Domains, **MCP & Plugins Hub**, Dot (proactive goals & clarifying questions), System Telemetry, Autonomy mode switches, and secure `.env` API key entry (`0600`).
* **Android Companion (`v5.1.0`, `versionCode 6`):**
  * **No Google Voice Search Popups:** Replaced `RecognizerIntent.ACTION_RECOGNIZE_SPEECH` with [`VictorVoiceEngine`](packaging/android/VictorCompanion/app/src/main/java/com/victor/assistant/VictorVoiceEngine.java) — direct 16 kHz mono `AudioRecord` PCM capture, adaptive noise-floor VAD, silence endpointing, live Orb metering, and **Hands-Free (`HF`)** continuous mode (transcribes via Gemini multimodal audio, Groq Whisper, or OpenAI Whisper).
  * **Local On-Device Voice DSP:** [`VictorAudioDsp`](packaging/android/VictorCompanion/app/src/main/java/com/victor/assistant/VictorAudioDsp.java) processes synthesized TTS WAVs locally (`metallic_bass`, `deep_bass`, `radio`) and streams through `AudioTrack`.
  * **Top-Middle Animated Wave & Orb Capsule:** [`VictorOverlayService`](packaging/android/VictorCompanion/app/src/main/java/com/victor/assistant/VictorOverlayService.java) docks at **top-middle** under the status bar with 5 live waveform bars, inline dropdown (`VOICE`, `FULL ORB`, `DASH`, `LOCK / UNLOCK`, `CENTER`, `AUTO ON / OFF`, `HIDE`), **orb position locking** (long-press or button), and non-intrusive pass-through flags.
  * **Full-Screen Immersive Orb Mode:** Hides system bars and native toolbars so the giant glowing Orb fills the phone screen with a floating action dock.
  * **Autonomous Mobile Task Manager:** [`VictorMobileAutopilot`](packaging/android/VictorCompanion/app/src/main/java/com/victor/assistant/VictorMobileAutopilot.java) triages incoming notifications in real time (with **OTP/2FA protection** and **prompt-injection quarantine**), prepares reply drafts without silently sending risky texts, and monitors battery/storage/RAM health every 60 seconds.
  * **Full-Phone Voice Control:** Accessibility UI automation (`tap x y`, fuzzy `contentDescription` taps, `long press`, `type`, `press enter`, screen-relative swipes, `read screen`, `split screen`, `power menu`), `open <app> and search/type <text>` macros, DND, ringer modes, brightness/volume %, settings shortcuts, camera/selfie/video, natural alarms/timers, calendar drafts, WhatsApp/email/SMS drafts, Maps navigation, YouTube search, and scored app aliases.
* **Plugins, MCP Hub & Auto-Response Engine (`core/plugin_manager.py`):**
  * **38 built-in app plugins** across creator/video, business/commerce, marketing/social, comms/productivity, dev/cloud, and automation, plus custom plugin registration.
  * **8 MCP preset templates** and full MCP Hub CRUD inside the dashboard (secret values are never echoed back to the UI).
  * **Auto-Response Engine** with prompt-injection quarantine and safe draft/auto policies.
* **Autonomy, Workflows & Safety:**
  * **`core/victor_autopilot.py`:** Background system, workspace, git, and unread email triage daemon loop.
  * **`core/workflow_memory.py`:** Save and deterministically replay multi-step tool workflows.
  * **Operational Autonomy + Hard Safety Gates:** `config/permissions.json` enables `trusted_execution: true` so desktop, media, shell, filesystem, process, package, and code workflows run without nagging popups, while **high-risk categories** (`security_audit`, `financial_execution`, `comms_send`) stay approval-gated (`"ask"`) and `core/safety.py` + `TwoTierSafeguard` block destructive commands, protected OS paths, secret exfiltration, and injected prompts.

---

## 🎙️ Voice Engine & Honest Voice Architecture

VICTOR does **not** use a custom proprietary recorded voice. It pairs **supported provider voices with speech direction and local real-time DSP shaping** (see [core/voice_profiles.py](core/voice_profiles.py) and [`StatefulAudioDSP`](core/live/audio_pipeline.py)):

| Profile | Provider Voice | Local DSP Effect | Character Direction |
| :--- | :--- | :--- | :--- |
| **`optimus_prime`** *(default)* | `Charon` | `metallic_bass` | Deep, resonant, commanding leader cadence (~3.5 ms comb delay + sub-bass low-pass) |
| **`megatron`** | `Fenrir` | `metallic_bass` | Cold, heavy metallic baritone |
| **`ultron`** | `Fenrir` | `radio` | Clipped, analytical cybernetic cadence |
| **`Victor`** (`butler`) | `Fenrir` | `none` | Polite, concise, dry-wit assistant |

Offline / fallback desktop TTS backends in [`core/speech.py`](core/speech.py): **Kokoro-82M** (`kokoro-onnx`), **Piper ONNX** (`piper-tts`), **Windows SAPI**, **macOS `say`**, **Linux `spd-say` / `espeak-ng`**, and optional **ElevenLabs** (only when both API key and voice ID are explicitly configured).

---

## ⚡ Multi-Tier AI Architecture

| Priority | Tier | Engine | Default / Capabilities | Activation |
| :--- | :--- | :--- | :--- | :--- |
| **1 (Primary)** | **Tier 1** | **Google Gemini Live API** | `gemini-3.1-flash-live-preview` · Sub-second bidirectional voice, live webcam & screen vision, parallel tool calls | `GEMINI_API_KEY` in `.env` or Dashboard Settings |
| **2 (Secondary)** | **Tier 2** | **OpenAI / Groq / OpenRouter** | Conversational reasoning, tool-calling & Whisper voice transcription on Android | `OPENAI_API_KEY` / provider key |
| **3 (Offline)** | **Tier 3** | **Local Ollama** | Multi-turn offline `/api/chat` tool execution across auto-discovered local models (`deepseek-r1:7b`, `qwen2.5-coder:7b`, etc.) | Local/LAN Ollama running at `localhost:11434` |

Override anytime via `VICTOR_PROVIDER=gemini|openai|ollama` or `--provider <name>`.

---

## 🧭 Core Architecture

```text
victor/
├── core/
│   ├── live/                  # Real-time full-duplex audio DSP, AEC/VAD, wake word, adaptive screen streamer, async tool dispatcher & router
│   ├── mcp_servers/           # Built-in MCP servers (pc-manager, security-posture, business-automation)
│   ├── plugin_manager.py      # 38 built-in plugins, 8 MCP presets, AutoResponseEngine
│   ├── victor_autopilot.py    # Background system/git/email triage daemon & 0600 .env key writer
│   ├── workflow_memory.py     # Save & deterministically replay multi-step workflows
│   ├── safeguards.py          # TwoTierSafeguard (allow / review_pause / block) & provenance checks
│   ├── speech.py              # Provider-independent local TTS queue (Kokoro, Piper, SAPI, say, espeak-ng)
│   ├── voice_profiles.py      # Style presets (optimus_prime, megatron, ultron, Victor)
│   ├── cyber_ops.py           # Authorized defensive recon, TLS/HTTP audits & VAPT reporting
│   ├── memory_store.py        # Persistent SQLite vault with provenance metadata
│   └── mobile_pc_link.py      # 6-digit pairing bridge between Desktop and Android VICTOR
├── interface/web/             # 3-mode Arc-Aurora Orb HUD, assets/victor_icon.{svg,png}, build.mjs
├── packaging/
│   ├── android/               # VictorCompanion APK project (v5.1.0, versionCode 6, build_apk.sh)
│   ├── windows/               # Windows PowerShell packaging
│   ├── linux/                 # Linux App/DEB packaging
│   └── macos/                 # macOS VICTOR.app packaging
├── skills/                    # 6 AST-safe built-in domain playbooks
├── docs/                      # GitHub Pages 3D Neural Memory City & brand SVG assets
├── wiki/                      # Detailed architecture, voice, safety & automation guides
└── tests/                     # P1–P7 unit, security, hygiene, branding & Android checks
```

---

## 🚀 Quick Start

### Windows (10 / 11)
```powershell
git clone https://github.com/Little-Sufi/victor.git
cd victor
powershell -ExecutionPolicy Bypass -File .\install.ps1
.\start.bat
```

### Linux (Ubuntu / Debian / Fedora / Arch)
```bash
git clone https://github.com/Little-Sufi/victor.git
cd victor
chmod +x install.sh && ./install.sh
./.venv/bin/python main.py
```

### macOS
```bash
git clone https://github.com/Little-Sufi/victor.git
cd victor
chmod +x packaging/macos/build_macos.sh
./packaging/macos/build_macos.sh
```

### Android Companion (`v5.1.0`)
1. Download the signed APK (`victor-assistant.apk`) from **[Releases](https://github.com/Little-Sufi/victor/releases/tag/v5.1.0)** or build locally with:
   ```bash
   export VICTOR_KEYSTORE_PASSWORD="your-strong-keystore-password"
   ./packaging/android/build_apk.sh
   ```
2. Install on Android 8.0+ (if upgrading from `v5.0.0`, uninstall the old APK once first).
3. Tap **SETUP → Configure AI Provider** (Gemini / Groq / OpenAI / Ollama LAN) for in-app voice & AI, then open **SETUP → System Access Checklist** to enable **Top-Middle Orb Overlay**, **Accessibility**, **Notification Hub**, **DND / Brightness**, **Battery Exemption**, and **Default Assistant**.

Full installation, voice tuning, and environment details live in **[SETUP_GUIDE.md](SETUP_GUIDE.md)**.

---

## 📚 Documentation & Wiki

* 🏛️ **[Architecture & Multi-Tier AI](wiki/Architecture-and-Multi-Tier-AI.md)**
* 🎙️ **[Voice Engine & DSP Audio](wiki/Voice-Engine-and-DSP-Audio.md)**
* 👁️ **[Vision & Screen Recon](wiki/Vision-and-Screen-Recon.md)**
* 🎮 **[Host Automation & Gaming](wiki/Host-Automation-and-Gaming.md)**
* 🛡️ **[Trusted Autonomy & Safety](wiki/Trusted-Autonomy-and-Safety.md)**
* ⚙️ **[Configuration & Environment](wiki/Configuration-and-Environment.md)**
* ❓ **[Troubleshooting & FAQ](wiki/Troubleshooting-and-FAQ.md)**

---

## 🧪 Verification

```bash
pytest tests/test_p[1-7]*.py -v
cd interface/web && npm run check && node build.mjs
```

---

## 🔒 Security & Credits

* **Zero Secret Leaks:** `.env`, keystores, logs, `node_modules/`, and `dist/` are excluded via `.gitignore`. API keys saved from the Dashboard write to `.env` with `0600` permissions.
* **Creator & Maintainer:** **[Little-Sufi](https://github.com/Little-Sufi)**
* **License:** [MIT License](LICENSE)

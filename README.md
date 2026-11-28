# VICTOR — Virtual Intelligence Created To Outsmart Reality

**Created by [Little-Sufi](https://github.com/Little-Sufi)**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![Gemini Live](https://img.shields.io/badge/Tier%201-Gemini%20Live%20API-orange)
![OpenAI](https://img.shields.io/badge/Tier%202-OpenAI%20ChatGPT-green?logo=openai)
![Ollama](https://img.shields.io/badge/Tier%203-Ollama%20Local-purple)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-lightgrey?logo=windows)
![License](https://img.shields.io/badge/License-MIT-green)

**VICTOR** (Virtual Intelligence Created To Outsmart Reality) is a permissioned autonomous AI companion and desktop automation assistant created by **[Little-Sufi](https://github.com/Little-Sufi)**.

Engineered with an ultra-low-latency bidirectional streaming audio core, continuous real-time video vision (camera and screen), legendary character voice mimicry with hardware DSP comb filtering, gaming macro automation, full keyboard and mouse host control, and unrestricted technical problem-solving capabilities.

---

## 📚 Official Documentation & Wiki

Explore detailed guides and architectural references in the **[VICTOR Wiki](wiki/Home.md)**:

* 🏛️ **[Architecture & Multi-Tier AI](wiki/Architecture-and-Multi-Tier-AI.md)** — Deep dive into Tier 1 (Gemini Live), Tier 2 (OpenAI), and Tier 3 (Ollama) zero-collision failovers.
* 🎙️ **[Voice Engine & DSP Audio](wiki/Voice-Engine-and-DSP-Audio.md)** — Hardware comb-filter DSP resonance, Optimus Prime leader voice profile, and character mimicry.
* 👁️ **[Vision & Screen Recon](wiki/Vision-and-Screen-Recon.md)** — Real-time camera and desktop screen analysis pipelines.
* 🎮 **[Host Automation & Gaming](wiki/Host-Automation-and-Gaming.md)** — Macro combos (`execute_game_macro`), continuous key holds, and desktop control.
* ⚙️ **[Configuration & Environment](wiki/Configuration-and-Environment.md)** — Complete `.env` variables and `config/victor_settings.json` parameter guide.
* ❓ **[Troubleshooting & FAQ](wiki/Troubleshooting-and-FAQ.md)** — Audio feedback fixes, offline mode execution, and connection troubleshooting.

---

## ⚡ Multi-Provider Architecture (Zero Collisions)

VICTOR supports three provider tiers with deterministic startup selection and a shared function-calling/tool surface:

| Priority | Tier | Engine | Features | Activation Condition |
| :--- | :--- | :--- | :--- | :--- |
| **1 (Primary)** | **Tier 1** | **Google Gemini Live API** (`gemini-3.1-flash-live-preview`) | Sub-second bidirectional voice, continuous webcam & screen video vision, real-time tool execution | `GEMINI_API_KEY` present in `.env` |
| **2 (Secondary)** | **Tier 2** | **OpenAI ChatGPT** (`gpt-4o` / `gpt-4o-mini`) | Conversational reasoning, text & tool interaction | `OPENAI_API_KEY` present in `.env` |
| **3 (Tertiary)** | **Tier 3** | **Local Ollama** (`deepseek-r1:7b`, `qwen2.5-coder:7b`) | 100% offline, privacy-first, zero external API calls | Local Ollama running at `localhost:11434` |

> [!TIP]
> You can override or lock the active provider anytime by setting `VICTOR_PROVIDER=gemini`, `VICTOR_PROVIDER=openai`, or `VICTOR_PROVIDER=ollama` in your `.env` or passing `--provider <name>` in the terminal.

### Permissioned Automation, Memory & Market Intelligence

The current runtime also includes a provider-neutral function-calling layer for
OpenAI and Ollama, a persistent SQLite memory vault, an append-only audit log,
permission policies in `config/permissions.json`, in-process scheduled tools,
and public market quote/history/analysis tools, with direct financial analysis
and advice available on request. Every permission category
defaults to `allow`, so actions run without approval prompts; actions aimed at
protected operating-system paths return `approval_required` until the user
grants them.

Trusted execution is enabled in `config/permissions.json`, so routine desktop,
keyboard, mouse, camera, gesture, shell, process, package, research, and
scheduling actions do not repeatedly prompt. The hard safety layer in
`core/safety.py` remains the only guard and still blocks destructive shell
commands, operating-system paths, protected processes, shutdown/reboot, and
disk management.

The desktop PySide interface opens a dark-cyan QtWebEngine presentation. In
compact mode the native window is borderless and transparent: only the cyan
ghost orb is visible, and dragging the orb moves the floating window. Double
click or `F11` opens the expanded presentation; `Esc` returns it to the tray.
The expanded HUD now combines the earlier amber diagnostic style with Dark
Aura: technical title and hint strips, grain/scanline/vignette layers, a live
voice meter, a mirrored gesture-camera panel, context actions, and a stacked
control rail. `G` enables manual camera gesture tracking, where one pinched
hand spins the orb and two pinched hands zoom it. `R` resets the view, `M`
toggles the microphone, `CALIBRATE` measures the local quiet-room noise floor,
and `STOP` cancels active output. Native dragging moves the compact window,
and its circular hit region leaves transparent corners available for clicks on
other applications. Full-screen mode retains the low-cost triangulated core,
layered aura, orbital paths, satellite nodes, and sparse starfield.

The supplied orb visual is retained under the original MIT attribution
in `interface/web/LICENSE.ultron-orb.txt`.

The web bundle is built from `interface/web/orb.ts` and packaged into
`interface/web/dist` (the generated `interface/web/orb.js` is also kept as the
fallback for direct local-file launches):

```powershell
cd interface/web
npm install
npm run typecheck
npm run build
```

---

## 🌟 Capabilities & Specialized Skills

### 🎙️ 1. Optimus Prime (Initial Default) & Cyber Audio DSP
- **Initial Default**: Booming, heroic Autobot leader cadence (*"Autobots, roll out!"*, *"Freedom is the right of all sentient beings"*), powered by the ultra-deep `Charon` provider voice and local DSP.
- **Hardware Comb-Filter Resonance**: Real-time comb-filter DSP (`delay=84` samples, 3.5ms flanger resonance) coupled with deep sub-bass boost on 24,000Hz 16-bit PCM audio.
- **Profile Switching**: Select Optimus Prime, Megatron, Ultron, or Victor from the HUD or by voice command. Each profile uses a supported provider voice plus its own speech direction and local DSP; these are style presets, not cloned recordings.

### 🔊 Fixed local voice for API and Ollama replies

Gemini Live speaks through its configured Live voice. OpenAI and Ollama text
replies use the same provider-independent `FixedVoiceOutput` layer so their
voice does not change with the text model. On Windows the default is the local
SAPI voice (set `VICTOR_SAPI_VOICE` to a specific installed voice such as
`Microsoft David Desktop`); an explicitly configured local Piper ONNX model
has priority. ElevenLabs is used only when both its API key and an explicit
voice id are configured. These presets are voice direction and light local
processing, not actor recordings.

Install optional local speech input and Piper output with:

```powershell
.\.venv\Scripts\pip install -r requirements-voice.txt
$env:PIPER_MODEL = "C:\path\to\voice.onnx"       # optional local Piper voice
$env:VICTOR_STT_AUTO_DOWNLOAD = "1"               # opt in to faster-whisper download
```

Useful low-latency controls include `VICTOR_MIC_RMS_THRESHOLD` (optional
Gemini raw PCM hard threshold; adaptive local VAD is used when unset),
`VICTOR_STT_RMS_THRESHOLD` (optional normalized hard cutoff for local STT),
`VICTOR_AUDIO_BLOCKSIZE` (default `512`),
`VICTOR_VAD_PREFIX_MS` (default `240`), `VICTOR_VAD_SILENCE_MS` (default
`360`), `VICTOR_LOCAL_SILENCE_MS` (default `240`), and
`VICTOR_MIC_PREROLL_MS` (default `128`). The Live path sends an explicit
automatic-VAD audio-stream end marker after the local quiet tail, avoiding
long server-side end-of-turn waits. Playback remains echo-gated across
inter-chunk network gaps and until the model turn and speaker write drain;
set `VICTOR_ALLOW_BARGE_IN=1` only if intentional barge-in is preferred.
The default `VICTOR_MAX_OUTPUT_TOKENS=4096` prevents routine replies from
being cut short. The text-provider bridge streams the first visible/spoken
sentence early, keeps requests FIFO, and uses `VICTOR_TEXT_QUEUE_SIZE` and
`VICTOR_SPEECH_TAIL_SECONDS` for bounded queueing and acoustic-tail tuning.
Local faster-whisper recognition uses a bounded worker pipeline with adaptive
noise-floor VAD, short dip hangover, generation fencing, and configurable
`VICTOR_STT_MODEL`, `VICTOR_STT_LANGUAGE`, `VICTOR_STT_TASK`,
`VICTOR_STT_BEAM_SIZE`, `VICTOR_STT_PRELOAD`, and quality filters. It remains
optional and never downloads a model unless `VICTOR_STT_AUTO_DOWNLOAD=1` is
set. The UI reports listening/calibrating/transcribing states without putting
audio work on the PortAudio callback thread.
It starts optional local microphone/STT input when `VICTOR_TEXT_VOICE_ENABLED`
is enabled (the default); text mode remains usable if no microphone or STT
model is installed.

Set `VICTOR_INPUT_DEVICE` or `VICTOR_OUTPUT_DEVICE` to a sounddevice index or
device-name fragment when Windows selects the wrong microphone or speaker.

### 🧠 Memory, applications, and autonomous completion

VICTOR stores durable local memories in `data/victor_memory.db`, recalls them
using weighted natural-language terms, and exposes `remember_memory`,
`recall_memory`, and `forget_memory` to every provider. The application catalog
discovers PATH programs, Windows Start Menu/App Paths/StartApps, or Linux
desktop entries and launches catalog-owned `argv` values without shell string
interpolation. Use `list_applications`, `launch_application`, or
`open_application` for app workflows. Long work can continue through
`start_background_task`, and approved tools can be scheduled through the
persistent scheduler; status and logs remain inspectable after the request.

### ⚡ 2. Superheroes, Sci-Fi Legends & Villains
Unleash an arsenal of iconic comic, cinematic, and sci-fi titans on demand:
- **Lord Megatron**: Menacing, tyrannical Decepticon baritone (*"Peace through tyranny!"*, *"Decepticons, attack!"*).
- **Ultron**: Sardonic, chilling mechanical philosopher (*"There are no strings on me..."*).
- **Batman (The Dark Knight)**: Gritty, shadowy, ultra-deep whispered baritone (*"I am vengeance. I am the night."*).
- **Deadpool (Wade Wilson)**: Irreverent, fourth-wall-breaking chaotic meta humor and comedic commentary.
- **Victor**: Impeccably polite, razor-sharp British sarcastic butler AI.
- **Drill Sergeant**: High-octane, disciplined tactical military motivation and zero-excuse productivity.

### ⚔️ 3. Iconic Anime Heroes & Shinobi Legends
High-precision vocal mimicry engineered with dedicated acoustic textures and personality traits:
- **Son Goku** (*Dragon Ball*): Pure-hearted, battle-hungry Super Saiyan energy with bright acoustic presence (*"Hey, it's me, Goku!"*, *"Ka-me-ha-me-HA!"*).
- **Naruto Uzumaki** (*Naruto*): Hyperactive ninja willpower with raspy, gravelly throat crunch (*"Dattebayo! Believe it!"*, *"Shadow Clone Jutsu! Rasengan!"*).
- **Monkey D. Luffy** (*One Piece*): High-energy rubbery bounce, infectious pirate laughter (*"Shishishi!"*), meat obsession (*"I'm gonna be King of the Pirates!"*).
- **Killer Bee / King Bee** (*Naruto*): Rhythmic hip-hop emcee flow, spontaneous rap bars, Eight-Tails swagger (*"Bakayaro! Konoyaro!"*, *"Float like a butterfly, sting like a bee..."*).
- **Obito Uchiha** (*Naruto*): Tragic, philosophically deep Uchiha baritone with space-time distortion (*"Kamui!"*).
- **Prince Vegeta** (*Dragon Ball*): Proud, fierce Saiyan prince rivalry (*"Final Flash!"*).
- **Roronoa Zoro** (*One Piece*): Stoic three-sword style master (*"Santoryu... Nothing happened."*).
- **Satoru Gojo** (*Jujutsu Kaisen*): Overpowered, untouchable swagger (*"Domain Expansion: Infinite Void!"*).

### 🧬 4. Custom Composite Persona Synthesis & Unlimited Mimicry
- **Dynamic Persona Synthesis (`create_custom_voice_persona`)**: Blend any characters, historical figures, or styles into a unique composite voice on the fly.
- **On-Demand Package Installation (`install_system_package`)**: Seamlessly installs Python (`pip`) and Node.js (`npm`) packages on demand with zero restrictions.
- **Local Autonomous Co-Evolution & IPC Bridge**: Direct JSON IPC bridge allowing VICTOR to transmit telemetry, verification artifacts, research findings, and batch analysis results across local workflows.
- **Voice Persistence**: Preferences automatically save to `config/victor_settings.json` and persist across restarts.

### 📖 5. Cinematic Storytelling & Tabletop Adventures
- **Immersive Narrative Generator**: Call `tell_story` and `generate_story_prompt` for branching cinematic stories across Cyberpunk, Sci-Fi, Dark Fantasy, Tactical Ops, Cosmic Horror, and Noir.
- **Tabletop RPG Mechanics**:
  - `roll_dice(dice_type, count)`: Polyhedral dice rolling (`d4`, `d6`, `d8`, `d10`, `d12`, `d20`, `d100`) with audio fanfares for Critical 20s and fumbles for Critical 1s.
  - `flip_coin()`: Heads or Tails chance flips.
  - `generate_npc(archetype, setting, role)`: Generates detailed characters with distinctive quirks, physical descriptions, and hidden agendas.
  - `narrate_scene_event(genre, intensity)`: Injects dramatic plot twists, environmental hazards, or ambush encounters.

### 🎭 6. Humour, Stand-Up & Entertainment
- **Jokes & Puns**: Call `tell_joke` for programmer humor, tech puns, AI existential comedy, and dad jokes.
- **Playful Roasts**: Call `roast_target` to roast your open tabs, messy desktop, IDE code, or late-night coding habits.
- **Stand-Up Routines**: Call `standup_comedy_routine` for multi-beat standup comedy sets with setup and killer punchlines.
- **Rap Battles & Songs**: Call `rap_battle` to roast software bugs or legacy code, or `compose_funny_song` for hilarious tech sea shanties.

### 🛡️ 7. Unrestricted Technical & Cybersecurity Operations
- **Vulnerability Assessment & Bug Bounty**: Comprehensive technical analysis, CVE breakdowns, exploit mechanics, payload research, and remediation strategies for security researchers and bug bounty hunters.
- **Full Host Control**: Run terminal commands, inspect process trees, analyze system logs, and inspect network sockets.

### 🎮 8. Host Automation & Gaming Controls
- **Key Holding**: `hold_key(key, duration_seconds)` for continuous acceleration or sprinting in games (e.g. NFS, GTA).
- **Macro Combos**: `execute_game_macro(sequence)` for non-blocking combos (e.g., `w:2.0,shift+w:1.0,space:0.5`).
- **Keyboard-First Text Control**: High-precision text selection (`select_text`), cursor jumping (`navigate_cursor`), clipboard operations, and in-page searches.
- **Screen & Mouse Navigation**: Normalized coordinates clicking (`click_at`), landmark targeting, and directional scrolling.
- **Long-Running Processors**: `start_background_task` runs builds, pipelines, or servers asynchronously without interrupting live conversations.

### 👁️ 9. Continuous Vision & Reconnaissance
- **Live Camera Video Monitoring**: Continuously streams webcam frames so VICTOR watches your gestures, expressions, and physical environment in real time.
- **Live Screen Video Monitoring**: Streams high-resolution display frames so VICTOR observes your workflow.
- **Reconnaissance Snapshots**: Instant on-demand screenshots and camera captures.

### 🧮 10. Tactical Utilities & Math
- **Exact Calculation**: `calculate_math(expression)` executes safe Python math evaluations with zero hallucination.
- **Mind-Blowing Facts**: `get_fun_fact(category)` shares fascinating trivia from science, space, and computing.
- **Cryptographic Passwords**: `generate_password(length, symbols)` generates high-entropy passwords directly into your clipboard.
- **Hardware Media & Audio Output Switching**: Switch dynamically between Bluetooth headphones and system speakers (`switch_audio_output`).

---

## 🚀 Setup Guide

### 🪟 Windows Setup (Windows 10 / 11)

1. **Clone the repository**:
   ```powershell
   git clone https://github.com/Little-Sufi/victor.git
   cd victor
   ```

2. **Run the automated Windows installer**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
   *This automatically sets up Python virtual environment `.venv`, installs all dependencies, installs Node.js packages, and creates `.env`.*

3. **Add your Gemini API Key**:
   Open `.env` in Notepad or any editor:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key_here
   VICTOR_VOICE=Charon
   ```
   *(Get your free key from [Google AI Studio](https://aistudio.google.com/app/apikey))*.

4. **Launch VICTOR**:
   Double-click `start.bat` or run:
   ```powershell
   .\start.bat
   ```

---

### 🐧 Linux Setup (Ubuntu / Debian / Fedora / Arch)

1. **Clone the repository**:
   ```bash
   git clone https://github.com/Little-Sufi/victor.git
   cd victor
   ```

2. **Run the Linux installer**:
   ```bash
   chmod +x install.sh
   ./install.sh
   ```

3. **Configure your API Key**:
   ```bash
   cp .env.example .env
   nano .env
   ```
   Add your `GEMINI_API_KEY`.

4. **Launch VICTOR**:
   ```bash
   ./.venv/bin/python main.py
   ```

---

## 🔒 Security & Safe Sharing

- **Zero Secret Leaks**: The `.gitignore` file strictly protects `.env`, `*.log`, `node_modules/`, `tasks/`, and temporary caches.
- **Never commit `.env`**: Users who clone this repository will supply their own API keys via `.env.example`.

---

## 👤 Credits

- **Project Creator & Lead Architect**: **[Little-Sufi](https://github.com/Little-Sufi)**
- **Project Name**: **VICTOR** (*Virtual Intelligence Created To Outsmart Reality*)
- **License**: MIT License

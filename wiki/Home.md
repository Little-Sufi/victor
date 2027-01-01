# VICTOR Wiki

Welcome to the official documentation for **VICTOR** (*Virtual Intelligence Created to Outsmart Reality*) — a cross-platform autonomous AI companion for **Windows, Linux, macOS, and Android**, created by **[Little-Sufi](https://github.com/Little-Sufi)**.

---

## Documentation Directory

| Section | Description |
| :--- | :--- |
| **[Architecture & Multi-Tier AI](Architecture-and-Multi-Tier-AI.md)** | Tier 1 (Gemini Live API), Tier 2 (OpenAI/Groq/OpenRouter), Tier 3 (Ollama local), plus the `core/live/*` real-time engine. |
| **[Voice Engine & DSP Audio](Voice-Engine-and-DSP-Audio.md)** | Provider voices + local `StatefulAudioDSP` (`metallic_bass`, `radio`, `deep_bass`), Kokoro-82M, Piper, and Android `VictorVoiceEngine`. |
| **[Vision & Screen Recon](Vision-and-Screen-Recon.md)** | Continuous camera and adaptive screen capture pipelines with privacy blackout zones. |
| **[Host Automation & Gaming](Host-Automation-and-Gaming.md)** | Desktop OS grounding, input arbiter, workflow memory, gaming macro combos, and Android Accessibility automation. |
| **[Trusted Autonomy & Safety](Trusted-Autonomy-and-Safety.md)** | Operational autonomy defaults (`trusted_execution: true`), approval-gated high-risk operations, `TwoTierSafeguard`, and prompt-injection quarantine. |
| **[Configuration & Environment](Configuration-and-Environment.md)** | `.env`, `config/victor_settings.json`, `config/permissions.json`, MCP servers, and 38 built-in plugins. |
| **[Troubleshooting & FAQ](Troubleshooting-and-FAQ.md)** | Audio tuning, Android special permissions, offline mode, and connection troubleshooting. |

---

## Highlights (`v5.1.0`)

* **3-Mode Desktop Companion:** Mini Orb capsule with dropdown, dedicated `244×244` Big Orb Studio, and Full Dashboard (`Always-on-Top` & `Hide` switches).
* **Android Companion (`v5.1.0`):** Zero Google voice search popups (`AudioRecord` + local `VictorAudioDsp`), animated **Top-Middle Wave & Orb Capsule** with **orb locking**, **Full-Screen Immersive Orb Mode**, and **`VictorMobileAutopilot`** background triage.
* **38 Built-In Plugins & 8 MCP Presets:** Manage apps and external tools directly inside the Dashboard with auto-response triage and secret-safe CRUD.
* **Background Autonomy & Workflow Memory:** Continuous system/git/email triage (`VictorAutopilot`) plus deterministic multi-step replay (`WorkflowMemory`).

---

## Licensing

VICTOR is released under the **MIT License**. Copyright (c) 2026–2027 **Little-Sufi**. See [`LICENSE`](../LICENSE).

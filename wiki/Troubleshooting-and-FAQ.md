# ❓ Troubleshooting & Frequently Asked Questions (FAQ)

### Q1: Gemini Live API returns WebSocket connection error.
* **Resolution**: Verify that `GEMINI_API_KEY` is valid and has access to the Live API preview models (`gemini-3.1-flash-live-preview`). At startup, VICTOR selects an available configured provider; use `--provider openai` or `--provider ollama` to choose a different provider explicitly.

---

### Q2: How do I run VICTOR completely offline?
1. Install [Ollama](https://ollama.ai) on your system.
2. Pull your desired offline model:
   ```bash
   ollama pull deepseek-r1:7b
   ```
3. Start VICTOR in offline mode:
   ```bash
   python main.py --provider ollama
   ```

---

### Q3: Audio echo or loopback feedback during voice streaming.
* **Resolution**: Use headphones or enable hardware acoustic echo cancellation (AEC) in your system sound settings. VICTOR processes audio in full-duplex mode at 24kHz.

### Q4: VICTOR appears to answer itself.
The live audio gate now stays closed for the complete physical speaker-buffer
duration plus an acoustic tail; it no longer reopens just because the async
output queue becomes empty. Use headphones or system AEC for the strongest
result, and tap the center HUD to mute/interrupt output immediately.

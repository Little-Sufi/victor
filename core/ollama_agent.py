"""
VICTOR AI - Dynamic Local Ollama Client (Tier 3 Offline Fallback)
Auto-discovers active/installed Ollama models dynamically with zero hardcoded model names.
"""
import asyncio
import json
import os
import urllib.request
from typing import Optional

from core.provider_manager import discover_ollama_models


class VictorOllamaAgent:
    def __init__(self, model_name: Optional[str] = None, ollama_host: Optional[str] = None):
        self.ollama_host = (ollama_host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
        if not self.ollama_host.startswith(("http://", "https://")):
            self.ollama_host = f"http://{self.ollama_host}"
        self.model_name = model_name or os.environ.get("VICTOR_OLLAMA_MODEL", "")

    def resolve_model(self) -> Optional[str]:
        if self.model_name:
            return self.model_name
        models = discover_ollama_models(host=self.ollama_host)
        return models[0] if models else None

    def chat(self, prompt: str) -> Optional[str]:
        model = self.resolve_model()
        if not model:
            return None
        payload = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.ollama_host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return (data.get("response") or "").strip() or None

    async def run(self):
        model = self.resolve_model()
        if not model:
            print("[Victor] No running or installed Ollama models detected.")
            return
        print(f"[Victor] Local Ollama ready using auto-detected model: {model}")
        await asyncio.sleep(0)

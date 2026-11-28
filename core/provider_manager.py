"""
VICTOR AI - Multi-Provider Dynamic Manager
Resolves active provider across Tier 1 (Gemini Live / API), Tier 2 (OpenAI),
and Tier 3 (Dynamic Local Ollama model discovery) with zero hardcoded defaults.
"""
import json
import os
import urllib.request
from typing import Dict, List, Optional

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except ImportError:
    pass


def _saved_provider() -> str:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "victor_settings.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle).get("provider", "")
        return str(value).strip().lower()
    except (OSError, json.JSONDecodeError):
        return ""


def _has_gemini() -> bool:
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    return bool(key and key not in ("paste_your_api_key_here", "your_gemini_api_key_here"))


def _has_openai() -> bool:
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    return bool(key and key != "your_openai_api_key_here")


def discover_ollama_models(host: Optional[str] = None, timeout: float = 1.5) -> List[str]:
    """Query local Ollama /api/ps and /api/tags dynamically (zero hardcoded model)."""
    base = (host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = f"http://{base}"
    models: List[str] = []
    for path in ("/api/ps", "/api/tags"):
        try:
            with urllib.request.urlopen(f"{base}{path}", timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                for item in data.get("models", []):
                    name = item.get("name") or item.get("model")
                    if name and name not in models:
                        models.append(name)
        except Exception:
            continue
    return models


def get_active_provider() -> str:
    """Resolve active AI provider dynamically from environment, settings, and live local LLMs."""
    override = os.environ.get("VICTOR_PROVIDER", "").strip().lower()
    if override in ("gemini", "openai", "chatgpt", "ollama"):
        if override in ("openai", "chatgpt"):
            return "openai"
        return override

    saved = _saved_provider()
    if saved in ("gemini", "openai", "chatgpt", "ollama"):
        if saved in ("openai", "chatgpt") and _has_openai():
            return "openai"
        if saved == "gemini" and _has_gemini():
            return "gemini"
        if saved == "ollama" and discover_ollama_models():
            return "ollama"

    if _has_gemini():
        return "gemini"
    if _has_openai():
        return "openai"
    if discover_ollama_models():
        return "ollama"
    return "gemini"


def get_provider_status() -> Dict[str, object]:
    """Return live availability matrix across Gemini, OpenAI, and dynamic local Ollama."""
    has_gemini = _has_gemini()
    has_openai = _has_openai()
    ollama_models = discover_ollama_models()
    active = get_active_provider()

    return {
        "active_provider": active,
        "tier1_gemini": {"configured": has_gemini, "priority": 1, "active": active == "gemini"},
        "tier2_openai": {"configured": has_openai, "priority": 2, "active": active == "openai"},
        "tier3_ollama": {
            "configured": bool(ollama_models),
            "priority": 3,
            "active": active == "ollama",
            "models": ollama_models,
        },
    }

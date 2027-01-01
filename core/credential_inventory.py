"""VICTOR Credential, Token & Host Dependency Inventory Manager.

Catalogs missing API tokens, OAuth files, OS binaries, and Python modules,
generates zero-stall structured secure intake prompts, and persists validated
credentials cleanly to .env with strict file permissions (0600 on POSIX).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any

from core.app_config import get_project_root


CREDENTIAL_CATALOG: list[dict[str, str]] = [
    {
        "env_key": "GITHUB_PERSONAL_ACCESS_TOKEN",
        "service": "GitHub MCP Server",
        "unlocks": "Automated repo inspection, issue triage, and pull request workflows",
        "prompt": "Enter GitHub Personal Access Token (ghp_... / github_pat_...)",
        "mcp_server": "github",
    },
    {
        "env_key": "BRAVE_API_KEY",
        "service": "Brave Search MCP Server",
        "unlocks": "High-volume live web & news indexing without fallback throttling",
        "prompt": "Enter Brave Search API Key",
        "mcp_server": "brave-search",
    },
    {
        "env_key": "GOOGLE_WORKSPACE_CREDENTIALS",
        "service": "Google Workspace Engine (Drive, Docs, Sheets, Calendar, Gmail)",
        "unlocks": "Live cloud file sync, calendar scheduling, spreadsheet ledgering",
        "prompt": "Provide path to Google OAuth credentials.json (or save at ~/.config/victor/google_credentials.json)",
        "mcp_server": "gdrive",
    },
    {
        "env_key": "COMPOSIO_API_KEY",
        "service": "Composio Multi-SaaS Gateway",
        "unlocks": "Managed OAuth actions across Gmail, Slack, HubSpot, Notion, and Sheets",
        "prompt": "Enter Composio API Key (optional unified OAuth SaaS bridge)",
        "mcp_server": "",
    },
    {
        "env_key": "TELEGRAM_BOT_TOKEN",
        "service": "Telegram Mobile Gateway",
        "unlocks": "24/7 two-way mobile push alerts and remote execution via Telegram bot",
        "prompt": "Enter Telegram Bot Token from @BotFather",
        "mcp_server": "",
    },
    {
        "env_key": "TELEGRAM_CHAT_ID",
        "service": "Telegram Authorized Chat",
        "unlocks": "Restricts remote Telegram bot control strictly to your chat ID",
        "prompt": "Enter numeric Telegram Chat ID",
        "mcp_server": "",
    },
    {
        "env_key": "EMAIL_ADDRESS",
        "service": "IMAP/SMTP Email Sentinel",
        "unlocks": "Autonomous inbox monitoring and outbound email drafting",
        "prompt": "Enter email address for IMAP/SMTP monitoring",
        "mcp_server": "",
    },
    {
        "env_key": "EMAIL_APP_PASSWORD",
        "service": "IMAP/SMTP Email Sentinel Auth",
        "unlocks": "App-specific password for encrypted IMAP/SMTP login",
        "prompt": "Enter App Password (masked input)",
        "mcp_server": "",
    },
    {
        "env_key": "WHATSAPP_ACCESS_TOKEN",
        "service": "WhatsApp Business Cloud API",
        "unlocks": "Automated WhatsApp messaging and client intake replies",
        "prompt": "Enter Meta WhatsApp Cloud Access Token",
        "mcp_server": "",
    },
    {
        "env_key": "WHATSAPP_PHONE_NUMBER_ID",
        "service": "WhatsApp Sender Endpoint",
        "unlocks": "Identifies outbound WhatsApp Business phone number ID",
        "prompt": "Enter WhatsApp Phone Number ID",
        "mcp_server": "",
    },
    {
        "env_key": "STRIPE_API_KEY",
        "service": "Stripe Business Automation",
        "unlocks": "Live overdue invoice recovery and automated revenue reconciliation",
        "prompt": "Enter Stripe Secret/Restricted API Key (sk_... / rk_...)",
        "mcp_server": "business-automation",
    },
    {
        "env_key": "META_ADS_ACCESS_TOKEN",
        "service": "Meta Marketing API",
        "unlocks": "Automated 7-day ROAS/CPA auditing and ad-spend reallocation",
        "prompt": "Enter Meta Marketing API Access Token",
        "mcp_server": "business-automation",
    },
    {
        "env_key": "ASTER_PHONE_URL",
        "service": "Aster Android MCP Bridge",
        "unlocks": "Direct Wi-Fi URL (e.g. http://192.168.x.x:8080) when USB ADB is disconnected",
        "prompt": "Enter Aster Phone Bridge URL (default http://127.0.0.1:8080)",
        "mcp_server": "phone-aster",
    },
    {
        "env_key": "OPENAI_API_KEY",
        "service": "Tier-2 Fallback Reasoning Agent",
        "unlocks": "Text-mode OpenAI fallback when Gemini Live is offline",
        "prompt": "Enter OpenAI API Key (sk-...)",
        "mcp_server": "",
    },
    {
        "env_key": "ELEVENLABS_API_KEY",
        "service": "ElevenLabs Neural TTS Backend",
        "unlocks": "Cloud expressive voice synthesis fallback",
        "prompt": "Enter ElevenLabs API Key",
        "mcp_server": "",
    },
]


class CredentialInventoryManager:
    """Audits configured credentials/dependencies and builds non-blocking prompt manifests."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = project_root or get_project_root()
        self.env_file = self.project_root / ".env"
        self.data_dir = self.project_root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_file = self.data_dir / "credential_inventory.json"

    def _read_env_keys(self) -> set[str]:
        keys: set[str] = set()
        if self.env_file.is_file():
            try:
                for line in self.env_file.read_text(encoding="utf-8").splitlines():
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#") and "=" in stripped:
                        k, v = stripped.split("=", 1)
                        if v.strip().strip('"').strip("'"):
                            keys.add(k.strip())
            except Exception:
                pass
        return keys

    def audit_inventory(self) -> dict[str, Any]:
        """Catalogs configured vs missing credentials, OS binaries, and Python modules."""
        env_keys = self._read_env_keys()
        google_creds = (Path.home() / ".config" / "victor" / "google_credentials.json").is_file()
        google_token = (Path.home() / ".config" / "victor" / "google_token.json").is_file()

        credentials_status: list[dict[str, Any]] = []
        missing_prompts: list[dict[str, Any]] = []

        for item in CREDENTIAL_CATALOG:
            key = item["env_key"]
            is_configured = bool(key in env_keys or os.getenv(key))
            if key == "GOOGLE_WORKSPACE_CREDENTIALS":
                is_configured = is_configured or google_creds or google_token

            credentials_status.append({
                "env_key": key,
                "service": item["service"],
                "status": "CONFIGURED" if is_configured else "MISSING",
                "mcp_server": item["mcp_server"],
            })
            if not is_configured:
                missing_prompts.append({
                    "prompt_id": f"cred_{key.lower()}",
                    "env_key": key,
                    "service": item["service"],
                    "prompt_text": item["prompt"],
                    "unlocks": item["unlocks"],
                    "masked": True,
                })

        os_binaries = {
            name: bool(shutil.which(name))
            for name in ("adb", "playerctl", "tesseract", "xdotool", "notify-send", "ffmpeg", "npx", "uvx", "docker")
        }

        py_modules: dict[str, bool] = {}
        for mod in ("google.genai", "PySide6", "mcp", "psutil", "pyautogui", "cv2", "imageio_ffmpeg", "pytesseract", "faster_whisper", "openai"):
            try:
                __import__(mod)
                py_modules[mod] = True
            except Exception:
                py_modules[mod] = False

        result = {
            "credentials": credentials_status,
            "missing_count": len(missing_prompts),
            "pending_prompts": missing_prompts,
            "os_binaries": os_binaries,
            "python_modules": py_modules,
            "manifest_path": str(self.manifest_file),
        }
        try:
            self.manifest_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except Exception:
            pass
        return result

    def stage_credential(self, env_key: str, value: str) -> dict[str, Any]:
        """Securely writes a credential into .env (0600 permissions) and activates matching MCP server."""
        import re

        clean_key = (env_key or "").strip().upper()
        clean_val = (value or "").strip()
        if not clean_key or not clean_val:
            return {"status": "error", "message": "Both env_key and non-empty value are required."}
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", clean_key):
            return {"status": "error", "message": f"Invalid environment variable key name: {clean_key}"}
        if "\n" in clean_val or "\r" in clean_val or "\x00" in clean_val:
            return {"status": "error", "message": "Credential value cannot contain newline or NUL characters."}
        escaped_val = clean_val.replace("\\", "\\\\").replace('"', '\\"')

        # Update or append line in .env
        lines: list[str] = []
        if self.env_file.is_file():
            lines = self.env_file.read_text(encoding="utf-8").splitlines()

        updated = False
        new_lines: list[str] = []
        for ln in lines:
            stripped = ln.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k, _ = stripped.split("=", 1)
                if k.strip() == clean_key:
                    new_lines.append(f'{clean_key}="{escaped_val}"')
                    updated = True
                    continue
            new_lines.append(ln)
        if not updated:
            new_lines.append(f'{clean_key}="{escaped_val}"')

        self.env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(self.env_file, stat.S_IRUSR | stat.S_IWUSR)
            except Exception:
                pass
        os.environ[clean_key] = clean_val

        # Enable mapped MCP server in config/mcp_servers.json if applicable
        enabled_server = ""
        mcp_cfg_path = self.project_root / "config" / "mcp_servers.json"
        for item in CREDENTIAL_CATALOG:
            if item["env_key"] == clean_key and item["mcp_server"]:
                srv_name = item["mcp_server"]
                if mcp_cfg_path.is_file():
                    try:
                        cfg = json.loads(mcp_cfg_path.read_text(encoding="utf-8"))
                        servers = cfg.get("mcpServers", {})
                        if srv_name in servers:
                            servers[srv_name]["enabled"] = True
                            if "env" in servers[srv_name] and clean_key in servers[srv_name]["env"]:
                                servers[srv_name]["env"][clean_key] = f"${{{clean_key}}}"
                            mcp_cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
                            enabled_server = srv_name
                    except Exception:
                        pass

        return {
            "status": "staged",
            "env_key": clean_key,
            "env_file": str(self.env_file),
            "enabled_mcp_server": enabled_server or None,
        }

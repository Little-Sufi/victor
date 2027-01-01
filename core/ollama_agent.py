"""
VICTOR AI - Offline Multi-Turn Ollama Agentic Engine (Tier 3 Offline Powerhouse)
Auto-discovers active/installed Ollama models dynamically with zero hardcoded model names,
and executes full multi-step tool calling (PC control, CyberOps, SkillForge, MCP, Memory).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import urllib.request
from typing import Any, Optional

from core.provider_manager import discover_ollama_models


class VictorOllamaAgent:
    """Offline-capable agentic chat & tool execution engine backed by local Ollama."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        ollama_host: Optional[str] = None,
        tool_runtime: Any = None,
    ) -> None:
        self.ollama_host = (ollama_host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")).rstrip("/")
        if not self.ollama_host.startswith(("http://", "https://")):
            self.ollama_host = f"http://{self.ollama_host}"
        self.model_name = model_name or os.environ.get("VICTOR_OLLAMA_MODEL", "")
        self.tool_runtime = tool_runtime

    def resolve_model(self) -> Optional[str]:
        if self.model_name:
            return self.model_name
        models = discover_ollama_models(host=self.ollama_host)
        return models[0] if models else None

    def _post_json(self, path: str, body: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
        payload = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            f"{self.ollama_host}{path}",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def chat(self, prompt: str) -> Optional[str]:
        """Single-turn fast response for lightweight fallback callers."""
        model = self.resolve_model()
        if not model:
            return None
        data = self._post_json("/api/generate", {"model": model, "prompt": prompt, "stream": False}, timeout=30)
        return (data.get("response") or "").strip() or None

    @staticmethod
    def _parse_xml_tool_calls(text: str) -> list[dict[str, Any]]:
        stripped = re.sub(r"```[\s\S]*?```", "", text or "")
        calls: list[dict[str, Any]] = []
        for name, raw_args in re.findall(
            r"<tool_call>\s*<name>([^<]+)</name>\s*<arguments>([\s\S]*?)</arguments>\s*</tool_call>",
            stripped,
            re.IGNORECASE,
        ):
            try:
                args = json.loads(raw_args.strip()) if raw_args.strip() else {}
            except json.JSONDecodeError:
                args = {}
            calls.append({"name": name.strip(), "arguments": args if isinstance(args, dict) else {}})
        return calls

    def run_agentic_chat(
        self,
        user_prompt: str,
        *,
        max_steps: int = 6,
        history: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Multi-turn `/api/chat` agentic loop supporting native Ollama `tool_calls` + XML fallback."""
        model = self.resolve_model()
        if not model:
            return {"ok": False, "error": "No Ollama model detected.", "reply": "", "tool_events": []}

        tools_schema = self.tool_runtime.openai_tools() if self.tool_runtime else []
        sys_prompt = (
            "You are VICTOR (Virtual Intelligence Created to Outsmart Reality), an autonomous desktop, "
            "engineering, and authorized cybersecurity operator. "
            "STRICT GROUNDING: Never invent, guess, or fabricate file contents, shell outputs, live prices, or device metrics; "
            "always run a real tool first or explicitly report what data/tool is unavailable."
        )
        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": user_prompt})

        tool_events: list[dict[str, Any]] = []
        final_reply = ""

        max_tools = int(os.getenv("OLLAMA_MAX_TOOLS", "64"))
        for _ in range(max_steps):
            req_body: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
            if tools_schema:
                req_body["tools"] = tools_schema[:max_tools] if max_tools > 0 else tools_schema
            data = self._post_json("/api/chat", req_body, timeout=90)
            msg = data.get("message") or {}
            content = (msg.get("content") or "").strip()
            native_calls = msg.get("tool_calls") or []
            parsed_calls: list[dict[str, Any]] = []

            for nc in native_calls:
                fn = nc.get("function") or {}
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                parsed_calls.append({"id": nc.get("id", ""), "name": fn.get("name", ""), "arguments": args})

            if not parsed_calls and content:
                parsed_calls = self._parse_xml_tool_calls(content)

            if not parsed_calls or not self.tool_runtime:
                final_reply = content
                break

            messages.append(msg or {"role": "assistant", "content": content})
            for call in parsed_calls:
                t_name = call["name"]
                t_args = call.get("arguments") or {}
                result_str = self.tool_runtime.execute_sync(t_name, t_args)
                tool_events.append({"tool": t_name, "arguments": t_args, "result": result_str})
                tool_msg: dict[str, Any] = {"role": "tool", "name": t_name, "content": result_str}
                if call.get("id"):
                    tool_msg["tool_call_id"] = call["id"]
                messages.append(tool_msg)
        else:
            if not final_reply:
                return {"ok": False, "model": model, "reply": "", "error": f"Exceeded max_steps ({max_steps})", "tool_events": tool_events}

        return {"ok": True, "model": model, "reply": final_reply, "tool_events": tool_events}

    async def run(self) -> None:
        model = self.resolve_model()
        if not model:
            print("[Victor] No running or installed Ollama models detected.")
            return
        print(f"[Victor] Local Ollama ready using auto-detected model: {model}")
        await asyncio.sleep(0)

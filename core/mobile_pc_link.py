"""Bidirectional Authenticated PC <-> Mobile Link Relay for VICTOR.

Allows Mobile VICTOR (Android APK) and Desktop VICTOR (Linux/Windows/macOS)
to pair via a 6-digit Security Code (or optional account-bound token),
exchange AI prompts/responses, synchronize device telemetry, dispatch remote
device commands, and transfer files/clipboard data securely over LAN or VPN.
"""

from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import secrets
import socket
import socketserver
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse


def _get_lan_ips() -> List[str]:
    ips: List[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.3)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and ip not in ips:
            ips.append(ip)
    except Exception:
        pass
    if "127.0.0.1" not in ips:
        ips.append("127.0.0.1")
    return ips


class VictorMobilePcLinkState:
    """Thread-safe pairing registry, sync history, transfer inbox, and mobile task queue."""

    def __init__(self, state_dir: Optional[Path] = None) -> None:
        self.state_dir = state_dir or (Path.home() / ".config" / "victor")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.state_dir / "pc_mobile_link.json"
        self._lock = threading.Lock()
        self.pairing_code: str = f"{secrets.randbelow(900000) + 100000}"
        self.devices: Dict[str, Dict[str, Any]] = {}
        self.messages: List[Dict[str, Any]] = []
        self.transfers: List[Dict[str, Any]] = []
        self.pending_mobile_tasks: List[Dict[str, Any]] = []
        self.latest_mobile_telemetry: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if not self.config_path.is_file():
            self._save()
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.pairing_code = str(data.get("pairing_code") or self.pairing_code)
                self.devices = dict(data.get("devices") or {})
        except Exception:
            pass

    def _save(self) -> None:
        try:
            self.config_path.write_text(json.dumps({
                "pairing_code": self.pairing_code,
                "devices": self.devices,
            }, indent=2), encoding="utf-8")
            if os.name != "nt":
                try:
                    os.chmod(self.config_path, 0o600)
                except OSError:
                    pass
        except Exception:
            pass

    def regenerate_code(self) -> str:
        with self._lock:
            self.pairing_code = f"{secrets.randbelow(900000) + 100000}"
            self._failed_pair_attempts = 0
            self._pair_lockout_until = 0.0
            self._save()
            return self.pairing_code

    def pair_device(self, code: str, device_name: str, device_id: str, account_email: str = "") -> Optional[Dict[str, Any]]:
        clean = str(code or "").strip()
        now = time.time()
        with self._lock:
            lockout_until = getattr(self, "_pair_lockout_until", 0.0)
            if now < lockout_until:
                return None
            if not clean or not hmac.compare_digest(clean, self.pairing_code):
                fails = getattr(self, "_failed_pair_attempts", 0) + 1
                self._failed_pair_attempts = fails
                if fails >= 5:
                    self._pair_lockout_until = now + 60.0
                    self._failed_pair_attempts = 0
                return None
            self._failed_pair_attempts = 0
            self._pair_lockout_until = 0.0
            token = secrets.token_hex(24)
            dev_id = device_id.strip() or f"android_{secrets.token_hex(4)}"
            entry = {
                "device_id": dev_id,
                "device_name": device_name.strip() or "Android VICTOR",
                "account_email": account_email.strip().lower(),
                "token": token,
                "paired_at": now,
                "last_seen": now,
            }
            self.devices[token] = entry
            self._save()
            return entry

    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        clean = (token or "").strip()
        with self._lock:
            dev = self.devices.get(clean)
            if dev:
                now = time.time()
                prev = float(dev.get("last_seen", 0.0))
                dev["last_seen"] = now
                if now - prev >= 60.0:
                    self._save()
            return dev

    def append_message(self, role: str, source: str, text: str) -> Dict[str, Any]:
        item = {"id": f"msg_{int(time.time()*1000)}_{secrets.token_hex(2)}", "role": role, "source": source, "text": text, "ts": time.time()}
        with self._lock:
            self.messages.append(item)
            if len(self.messages) > 200:
                del self.messages[:-200]
        return item

    def queue_mobile_task(self, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        task = {"task_id": f"mob_{int(time.time()*1000)}_{secrets.token_hex(2)}", "action": action, "payload": payload, "ts": time.time()}
        with self._lock:
            self.pending_mobile_tasks.append(task)
        return task

    def pop_mobile_tasks(self) -> List[Dict[str, Any]]:
        with self._lock:
            tasks = list(self.pending_mobile_tasks)
            self.pending_mobile_tasks.clear()
            return tasks

    def add_transfer(self, sender: str, kind: str, title: str, content: str) -> Dict[str, Any]:
        entry = {
            "id": f"tx_{int(time.time()*1000)}_{secrets.token_hex(2)}",
            "sender": sender,
            "kind": kind,
            "title": title,
            "content": content,
            "ts": time.time(),
        }
        with self._lock:
            self.transfers.append(entry)
            if len(self.transfers) > 100:
                del self.transfers[:-100]
        return entry


class _LinkHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class VictorMobilePcLinkServer:
    """Runs persistent HTTP/JSON relay server on 127.0.0.1:8775 (configurable via VICTOR_PC_LINK_HOST) for Mobile <-> PC VICTOR sync."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8775,
        state_dir: Optional[Path] = None,
        ai_handler: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.host = os.getenv("VICTOR_PC_LINK_HOST", host)
        self.port = port
        self.state = VictorMobilePcLinkState(state_dir=state_dir)
        self.ai_handler = ai_handler
        self._server: Optional[_LinkHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def _default_ai_reply(self, prompt: str) -> str:
        if callable(self.ai_handler):
            return str(self.ai_handler(prompt))
        from core.pc_control import get_full_pc_telemetry, run_pc_shell
        low = prompt.lower().strip()
        if low.startswith(("run ", "cmd ", "exec ", "shell ")):
            cmd = prompt.split(" ", 1)[1].strip()
            r = run_pc_shell(cmd)
            return f"[PC Shell exit={r['returncode']}]\n{r['stdout']}\n{r['stderr']}".strip()
        try:
            from core.ollama_agent import VictorOllamaAgent
            agent = VictorOllamaAgent()
            if agent.resolve_model():
                res = agent.run_agentic_chat(prompt)
                if isinstance(res, dict) and res.get("reply"):
                    return str(res["reply"])
        except Exception:
            pass
        return json.dumps({"pc_telemetry": get_full_pc_telemetry(), "note": "Local AI model offline; telemetry ready."}, indent=2)

    def start(self) -> None:
        parent = self
        max_body_bytes = 1024 * 1024

        class Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, code: int, body: Dict[str, Any]) -> None:
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                allowed_origin = os.getenv("VICTOR_PC_LINK_ORIGIN", "")
                if allowed_origin:
                    self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Victor-Token")
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> Dict[str, Any]:
                try:
                    n = int(self.headers.get("Content-Length", 0) or 0)
                except ValueError:
                    return {}
                if n <= 0 or n > max_body_bytes:
                    return {}
                raw = self.rfile.read(n).decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw) if raw.strip() else {}
                    return parsed if isinstance(parsed, dict) else {}
                except json.JSONDecodeError:
                    return {}

            def _require_auth(self) -> Optional[Dict[str, Any]]:
                tok = self.headers.get("X-Victor-Token", "")
                dev = parent.state.verify_token(tok)
                if not dev:
                    self._send(401, {"error": "Unauthorized. Pair your Mobile VICTOR using the 6-digit PC security code."})
                    return None
                return dev

            def do_OPTIONS(self):
                self.send_response(204)
                allowed_origin = os.getenv("VICTOR_PC_LINK_ORIGIN", "")
                if allowed_origin:
                    self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Victor-Token")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.end_headers()

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/api/info":
                    from core.pc_control import get_full_pc_telemetry
                    t = get_full_pc_telemetry()
                    self._send(200, {
                        "service": "VICTOR-PC-Link",
                        "os": t["os"],
                        "hostname": t["hostname"],
                        "lan_ips": _get_lan_ips(),
                        "port": parent.port,
                        "paired_devices": len(parent.state.devices),
                    })
                    return

                if path == "/api/pc/telemetry":
                    if not self._require_auth():
                        return
                    from core.pc_control import get_full_pc_telemetry
                    self._send(200, get_full_pc_telemetry())
                    return

                if path == "/api/sync/messages":
                    if not self._require_auth():
                        return
                    self._send(200, {"messages": parent.state.messages[-50:]})
                    return

                if path == "/api/transfer/inbox":
                    if not self._require_auth():
                        return
                    self._send(200, {"transfers": parent.state.transfers[-30:]})
                    return

                self._send(404, {"error": f"Unknown endpoint: {path}"})

            def do_POST(self):
                path = urlparse(self.path).path
                body = self._read_json()

                if path == "/api/pair":
                    res = parent.state.pair_device(
                        code=str(body.get("code") or ""),
                        device_name=str(body.get("device_name") or "Android VICTOR"),
                        device_id=str(body.get("device_id") or ""),
                        account_email=str(body.get("account_email") or ""),
                    )
                    if not res:
                        self._send(403, {"paired": False, "error": "Invalid 6-digit security pairing code."})
                        return
                    from core.pc_control import get_full_pc_telemetry
                    t = get_full_pc_telemetry()
                    self._send(200, {
                        "paired": True,
                        "session_token": res["token"],
                        "pc_hostname": t["hostname"],
                        "pc_os": t["os"],
                    })
                    return

                dev = self._require_auth()
                if not dev:
                    return

                if path == "/api/chat":
                    prompt = str(body.get("prompt") or "").strip()
                    if not prompt:
                        self._send(400, {"error": "Missing prompt."})
                        return
                    parent.state.append_message("user", dev.get("device_name", "mobile"), prompt)
                    reply = parent._default_ai_reply(prompt)
                    parent.state.append_message("assistant", "pc_victor", reply)
                    self._send(200, {"reply": reply, "messages": parent.state.messages[-20:]})
                    return

                if path == "/api/pc/exec":
                    from core.pc_control import control_pc_action
                    action = str(body.get("action") or "shell")
                    params = body.get("params") or {"command": body.get("command", "")}
                    self._send(200, control_pc_action(action, params))
                    return

                if path == "/api/sync/telemetry":
                    parent.state.latest_mobile_telemetry = {
                        **(body.get("telemetry") or body),
                        "device_name": dev.get("device_name"),
                        "updated_at": time.time(),
                    }
                    tasks = parent.state.pop_mobile_tasks()
                    self._send(200, {
                        "ok": True,
                        "pending_mobile_tasks": tasks,
                        "unread_transfers": len(parent.state.transfers),
                    })
                    return

                if path == "/api/mobile/dispatch":
                    task = parent.state.queue_mobile_task(
                        action=str(body.get("action") or "speak"),
                        payload=body.get("payload") or {},
                    )
                    self._send(200, {"queued": True, "task": task})
                    return

                if path == "/api/transfer/send":
                    item = parent.state.add_transfer(
                        sender=str(body.get("sender") or dev.get("device_name") or "mobile"),
                        kind=str(body.get("kind") or "text"),
                        title=str(body.get("title") or "AI Data Drop"),
                        content=str(body.get("content") or ""),
                    )
                    self._send(200, {"ok": True, "item": item})
                    return

                if path == "/api/sync/messages":
                    msg = parent.state.append_message(
                        role=str(body.get("role") or "user"),
                        source=str(body.get("source") or dev.get("device_name") or "mobile"),
                        text=str(body.get("text") or ""),
                    )
                    self._send(200, {"ok": True, "message": msg})
                    return

                self._send(404, {"error": f"Unknown endpoint: {path}"})

            def log_message(self, format, *args):
                pass

        self._server = _LinkHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

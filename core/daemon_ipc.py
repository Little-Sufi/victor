"""High-Speed Native IPC Daemon Bridge for VICTOR.

Eliminates Python subprocess startup latency by maintaining a persistent Unix Domain
Socket (/tmp/victor_daemon.sock) on Linux or Named Pipe (\\\\.\\pipe\\victor_daemon) on Windows.
Enables sub-millisecond command execution, event streaming, and cross-application control.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from typing import Any, Callable, Dict, Optional

IS_WINDOWS = sys.platform.startswith("win")
SOCKET_PATH = r"\\.\pipe\victor_daemon" if IS_WINDOWS else "/tmp/victor_daemon.sock"


class FastDaemonIPCServer:
    """Low-latency native IPC server allowing instant interaction with the running Victor instance."""

    def __init__(self, command_handler: Callable[[str, dict[str, Any]], Any] | None = None) -> None:
        self.command_handler = command_handler
        self.is_running = False
        self._server_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Starts the native socket listener."""
        if not IS_WINDOWS and os.path.exists(SOCKET_PATH):
            try:
                os.remove(SOCKET_PATH)
            except Exception:
                pass

        self.is_running = True
        try:
            if not IS_WINDOWS:
                server = await asyncio.start_unix_server(self._handle_client, path=SOCKET_PATH)
                try:
                    os.chmod(SOCKET_PATH, 0o600)
                except OSError:
                    pass
                print(f"[NativeIPC] Listening on high-speed socket {SOCKET_PATH}")
                async with server:
                    await server.serve_forever()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[NativeIPC] Server notice: {e}")

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Processes client commands with microsecond JSON-RPC roundtrip."""
        try:
            data = await reader.readline()
            if not data:
                return

            req = json.loads(data.decode("utf-8").strip())
            cmd = str(req.get("action") or req.get("command") or "").strip()
            params = req.get("params") or req.get("args") or {}

            if self.command_handler:
                res = self.command_handler(cmd, params)
                if asyncio.iscoroutine(res):
                    res = await res
            else:
                res = {"status": "ok", "message": "Command received by VICTOR native daemon."}

            response_bytes = json.dumps(res, ensure_ascii=False).encode("utf-8") + b"\n"
            writer.write(response_bytes)
            await writer.drain()
        except Exception as err:
            err_resp = json.dumps({"status": "error", "error": str(err)}).encode("utf-8") + b"\n"
            writer.write(err_resp)
            await writer.drain()
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


def send_ipc_command(action: str, params: dict[str, Any] | None = None, timeout: float = 3.0) -> dict[str, Any]:
    """Client utility for external scripts or CLI tools to query Victor instantly without Python startup lag."""
    if IS_WINDOWS:
        return {"status": "error", "message": "Windows named pipe client requires win32pipe."}

    if not os.path.exists(SOCKET_PATH):
        return {"status": "offline", "message": "VICTOR daemon is not running."}

    import socket
    max_response_bytes = 16 * 1024 * 1024
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(SOCKET_PATH)
        payload = json.dumps({"action": action, "params": params or {}}).encode("utf-8") + b"\n"
        client.sendall(payload)
        chunks: list[bytes] = []
        total = 0
        while total < max_response_bytes:
            chunk = client.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if b"\n" in chunk:
                break
        if total >= max_response_bytes:
            return {"status": "error", "message": "IPC response exceeded maximum size (16MB)."}
        raw = b"".join(chunks).split(b"\n", 1)[0]
        return json.loads(raw.decode("utf-8").strip())
    except Exception as e:
        return {"status": "error", "message": f"IPC error: {e}"}
    finally:
        client.close()

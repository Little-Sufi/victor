"""Tests for VICTOR CyberOps, SkillForge, 3D Second Brain, Offline Ollama Tool Loop & Kokoro TTS."""

from __future__ import annotations

import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from core.cyber_ops import CyberOpsEngine
from core.memory_store import MemoryStore
from core.ollama_agent import VictorOllamaAgent
from core.self_modification import SelfModificationEngine
from core.skill_forge import SkillForge
from core.speech import SpeechBackendUnavailable, _select_backend
from core.tool_registry import ToolRuntime


class _DummyAgent:
    pass


def test_cyber_ops_live_port_http_and_exposure_soft404(tmp_path: Path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/.env":
                body = b"API_SECRET=dummy_lab_val\nDEBUG=true\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/robots.txt":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"User-agent: *\nDisallow: /admin\n")
            else:
                # Soft-404 HTML page for arbitrary missing paths
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body>Not found</body></html>")

        def log_message(self, *_args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        ops = CyberOpsEngine(project_root=tmp_path)
        scan = ops.port_service_scan("127.0.0.1", ports=[port, 1])
        open_nums = [x["port"] for x in scan["open_ports"]]
        assert port in open_nums

        audit = ops.http_security_audit(f"http://127.0.0.1:{port}")
        assert audit["status"] == 200
        assert audit["findings_count"] >= 4

        probe = ops.web_exposure_probe(f"http://127.0.0.1:{port}")
        exposed_paths = {x["path"] for x in probe["exposed"]}
        assert "/.env" in exposed_paths
        assert "/robots.txt" in exposed_paths
        # Soft-404 HTML fallback on /swagger.json or /.git/HEAD must NOT trigger false positives
        assert "/swagger.json" not in exposed_paths
        assert "/.git/HEAD" not in exposed_paths

        rep = ops.generate_pentest_report("Lab Audit", "127.0.0.1", [{"severity": "HIGH", "title": "Exposed .env"}])
        assert Path(rep["report_path"]).is_file()
    finally:
        srv.shutdown()


def test_cyber_crypto_and_jwt():
    ops = CyberOpsEngine()
    h = ops.crypto_utility("hash", "victor", "sha256")
    assert len(h["digest"]) == 64
    ident = ops.crypto_utility("identify_hash", h["digest"])
    assert ident["likely_type"] == "SHA-256"

    hdr = base64.urlsafe_b64encode(b'{"alg":"HS256"}').decode().rstrip("=")
    pld = base64.urlsafe_b64encode(b'{"sub":"admin","role":"pentest"}').decode().rstrip("=")
    jwt_res = ops.crypto_utility("jwt_decode", f"{hdr}.{pld}.sig")
    assert jwt_res["payload"]["role"] == "pentest"
    assert jwt_res["has_signature"] is True


def test_skill_forge_validation_and_runtime_hot_register(tmp_path: Path):
    mem = MemoryStore(path=str(tmp_path / "mem.db"))
    rt = ToolRuntime(_DummyAgent(), memory=mem)
    forge = SkillForge(skills_dir=tmp_path / "skills")

    bad = forge.create_skill("bad_skill", "broken", "def nope(: pass")
    assert bad["ok"] is False

    good = forge.create_skill(
        "banner_check",
        "Check banner string",
        "def run(target: str) -> str:\n    return f'audited:{target}'\n",
        runtime=rt,
    )
    assert good["ok"] is True
    assert "skill_banner_check" in rt.tools
    assert rt.execute_sync("skill_banner_check", {"target": "lab1"}) == "audited:lab1"


def test_memory_vault_index_and_3d_graph(tmp_path: Path):
    vault = tmp_path / "obsidian"
    vault.mkdir()
    (vault / "recon_notes.md").write_text("#nmap #pentest\nChecked port 443 TLS.", encoding="utf-8")
    (vault / "exploit_notes.md").write_text("#xss #web\nReflected canary payload verified.", encoding="utf-8")

    mem = MemoryStore(path=str(tmp_path / "mem.db"))
    res = mem.index_markdown_vault(str(vault))
    assert res["indexed"] == 2

    graph = mem.export_3d_graph()
    assert len(graph["nodes"]) == 2
    assert all(k in graph["nodes"][0] for k in ("x", "y", "z", "category"))
    assert len(graph["edges"]) >= 1  # shared #obsidian tag links them


def test_ollama_agentic_multi_turn_tool_loop(tmp_path: Path):
    mem = MemoryStore(path=str(tmp_path / "mem.db"))
    rt = ToolRuntime(_DummyAgent(), memory=mem)
    assert "cyber_recon_dns_ssl" in rt.tools
    assert "forge_create_skill" in rt.tools
    assert "memory_export_3d_graph" in rt.tools

    turns = {"n": 0}

    class OllamaMockHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            turns["n"] += 1
            if turns["n"] == 1:
                resp = {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {"function": {"name": "cyber_crypto_utility", "arguments": {"action": "hash", "data": "victor", "algorithm": "sha256"}}}
                        ],
                    }
                }
            else:
                resp = {"message": {"role": "assistant", "content": "Hash computed cleanly via local tool."}}
            body = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), OllamaMockHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        agent = VictorOllamaAgent(model_name="qwen2.5-coder:7b", ollama_host=f"http://127.0.0.1:{port}", tool_runtime=rt)
        res = agent.run_agentic_chat("Hash the string victor with sha256")
        assert res["ok"] is True
        assert len(res["tool_events"]) == 1
        assert res["tool_events"][0]["tool"] == "cyber_crypto_utility"
        assert "Hash computed cleanly" in res["reply"]
    finally:
        srv.shutdown()


def test_kokoro_backend_guard_and_cross_platform_self_mod(monkeypatch):
    monkeypatch.setenv("VICTOR_SPEECH_BACKEND", "kokoro")
    monkeypatch.delenv("KOKORO_MODEL", raising=False)
    with pytest.raises(SpeechBackendUnavailable):
        _select_backend()

    sm = SelfModificationEngine()
    assert sm.project_root.exists()


def test_local_autonomous_batch_analyze_and_artifact(tmp_path: Path):
    from core.local_workflow_engine import LocalAutonomousEngine

    (tmp_path / "good.py").write_text("x = 1 + 2\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")

    eng = LocalAutonomousEngine(project_root=tmp_path)
    batch = eng.batch_analyze_directory(str(tmp_path))
    assert batch["ok"] is True
    assert batch["files_scanned"] == 2
    assert batch["syntax_errors_count"] == 1
    assert batch["syntax_errors"][0]["file"] == "bad.py"

    art = eng.verify_and_record_artifact("Good Script Check", "python3 good.py", cwd=str(tmp_path))
    assert art["passed"] is True
    assert Path(art["artifact_path"]).is_file()


def test_victor_echo_suppression_intent_grasp_and_swarm(tmp_path: Path):
    import numpy as np
    from core.agent_swarm import AgentSwarmEngine
    from core.audio_input import LocalSpeechInput
    from core.connectors.phone_bridge import PhoneBridge
    from core.context_grasp import parse_user_intent

    # 1. Negation intent fix: ordinary "not"/"keep" must NOT become close_except
    assert parse_user_intent("do not run nmap yet")["intent"] == "general"
    assert parse_user_intent("keep my notes safe")["intent"] == "general"
    assert parse_user_intent("close all tabs except GitHub")["intent"] == "close_except"

    # 2. PhoneBridge never fabricates phantom missed calls
    alerts = json.loads(PhoneBridge().check_notifications())
    assert alerts["count"] == 0 and alerts["pending_alerts"] == []

    # 3. Echo tail cooldown keeps mic suppressed for tail window after speech stops
    state = {"suppressed": True}
    stt = LocalSpeechInput(is_suppressed=lambda: state["suppressed"])
    stt.echo_tail_seconds = 0.5
    frame = (np.ones(480, dtype=np.int16) * 2000)
    assert stt._consume_frame(frame) is False
    state["suppressed"] = False
    # Still within 500ms echo tail immediately after speech stops -> must reject
    assert stt._is_currently_suppressed() is True

    # 4. AgentSwarmEngine real multi-agent run against local Ollama mock + real website files
    class SwarmOllamaMock(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = json.dumps({"message": {"role": "assistant", "content": "Role completed verified step."}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), SwarmOllamaMock)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        rt = ToolRuntime(_DummyAgent(), memory=MemoryStore(path=str(tmp_path / "m2.db")))
        assert "swarm_deploy" in rt.tools
        swarm = AgentSwarmEngine(tool_runtime=rt, ollama_host=f"http://127.0.0.1:{port}")
        out = json.loads(swarm.deploy_swarm("Build scanner", agents_count=2, model_overrides={"architect": "qwen2.5", "engineer": "gemma4"}))
        assert out["status"] == "COMPLETED" and out["agents_executed"] == 2

        site = json.loads(swarm.design_and_build_website("sec_dash", "Live telemetry portal", output_dir=str(tmp_path / "site")))
        assert all(Path(p).is_file() for p in site["files_created"])
    finally:
        srv.shutdown()

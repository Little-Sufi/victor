"""Provider-neutral function calling registry for VICTOR."""

from __future__ import annotations

import inspect
import json
import logging
import types
from dataclasses import dataclass
from typing import Any, Callable, Union, get_args, get_origin

from .market_data import MarketData
from .memory_store import MemoryStore
from .permissions import PermissionManager
from .public_research import fetch_web_page as _fetch_web_page
from .public_research import search_public_profile
from .scheduler import ScheduledTaskManager

logger = logging.getLogger("victor.tools")


@dataclass
class RegisteredTool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]


def _json_type(annotation: Any) -> str:
    if isinstance(annotation, str):
        normalized = annotation.replace(" ", "").lower()
        if "|" in normalized:
            parts = [p for p in normalized.split("|") if p not in {"none", "nonetype"}]
            if parts:
                return _json_type(parts[0])
        if normalized.startswith(("optional[", "typing.optional[")) and normalized.endswith("]"):
            inner = normalized[normalized.index("[") + 1 : -1]
            return _json_type(inner)
        if normalized in {"int", "builtins.int"}:
            return "integer"
        if normalized in {"float", "builtins.float"}:
            return "number"
        if normalized in {"bool", "builtins.bool"}:
            return "boolean"
        if normalized in {"list", "tuple", "set", "builtins.list", "builtins.tuple", "builtins.set"} or normalized.startswith(("list[", "tuple[", "set[")):
            return "array"
        if normalized in {"dict", "builtins.dict"} or normalized.startswith("dict["):
            return "object"
        return "string"
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        non_none = [arg for arg in get_args(annotation) if arg is not type(None)]
        if non_none:
            return _json_type(non_none[0])
    if origin in (list, tuple, set) or annotation in (list, tuple, set):
        return "array"
    if origin is dict or annotation is dict:
        return "object"
    if annotation in (int,):
        return "integer"
    if annotation in (float,):
        return "number"
    if annotation in (bool,):
        return "boolean"
    return "string"


def schema_for(handler: Callable[..., Any]) -> dict[str, Any]:
    signature = inspect.signature(handler)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, parameter in signature.parameters.items():
        if name in {"self", "kwargs", "args"}:
            continue
        annotation = parameter.annotation if parameter.annotation is not inspect.Parameter.empty else str
        prop: dict[str, Any] = {"type": _json_type(annotation)}
        if parameter.default is not inspect.Parameter.empty:
            prop["default"] = parameter.default
        else:
            required.append(name)
        properties[name] = prop
    result: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        result["required"] = required
    return result


class ServiceTools:
    """Provider-neutral tools that do not depend on Gemini Live internals."""

    def __init__(self, runtime: "ToolRuntime") -> None:
        self.runtime = runtime

    def remember_memory(self, content: str, category: str = "general", tags: str = "", importance: float = 0.7) -> str:
        """Persist a fact, preference, project detail, or instruction in VICTOR's local memory."""
        tag_list = [item.strip() for item in tags.split(",") if item.strip()]
        memory_id = self.runtime.memory.remember(content, category=category, tags=tag_list, importance=importance)
        return f"Memory stored with id {memory_id}."

    def recall_memory(self, query: str = "", category: str = "", limit: int = 10) -> str:
        """Recall relevant persistent memories from VICTOR's local vault."""
        return json.dumps(self.runtime.memory.recall(query, category=category, limit=limit), ensure_ascii=False)

    def forget_memory(self, memory_id: str) -> str:
        """Archive a persistent memory by id."""
        return "Memory archived." if self.runtime.memory.forget(memory_id) else "Memory id not found."

    def get_market_quote(self, symbol: str) -> str:
        """Read a public market quote for a ticker, index, currency pair, or crypto symbol."""
        return json.dumps(self.runtime.market.quote(symbol), ensure_ascii=False)

    def get_market_history(self, symbol: str, range_name: str = "1mo", interval: str = "1d") -> str:
        """Read public historical market prices for a symbol over a chosen range."""
        return json.dumps(self.runtime.market.history(symbol, range_name, interval), ensure_ascii=False)

    def analyze_market(self, symbol: str, range_name: str = "6mo", interval: str = "1d") -> str:
        """Compute a trend, volatility, support, and resistance snapshot for a symbol."""
        return json.dumps(self.runtime.market.analyze(symbol, range_name, interval), ensure_ascii=False)

    def research_public_profile(self, query: str, limit: int = 8) -> str:
        """Run an unrestricted web research query and return reference snippets."""
        return search_public_profile(query, limit)

    def web_search(self, query: str, limit: int = 8) -> str:
        """Search the entire open web with no domain, topic, protocol, or content restriction."""
        return search_public_profile(query, limit)

    def fetch_web_page(self, url: str, max_chars: int = 12000) -> str:
        """Read the title and text of any URL, link, or video page; nothing is host-filtered."""
        return _fetch_web_page(url, max_chars)

    def permission_status(self) -> str:
        """Show the active VICTOR permission policies and pending approval requests."""
        return json.dumps(self.runtime.permissions.describe(), ensure_ascii=False)

    def request_permission(self, action: str, reason: str = "") -> str:
        """Create a permission request without executing the protected action."""
        decision = self.runtime.permissions.check(action, {"reason": reason})
        return json.dumps({"allowed": decision.allowed, "status": decision.status, "action": decision.action, "request_id": decision.request_id, "message": decision.message})

    def grant_permission(self, action: str, persistent: bool = False, request_id: str = "", confirmation: str = "") -> str:
        """Grant an action category for this session or persistently."""
        if confirmation.strip().lower() not in {"i approve", "approved", "confirm"}:
            return "Explicit user confirmation is required. Call again with confirmation='I approve'."
        return self.runtime.permissions.grant(action, persistent=persistent, request_id=request_id)

    def revoke_permission(self, action: str) -> str:
        """Revoke a session grant and restore the category's default policy."""
        return self.runtime.permissions.revoke(action)

    def schedule_tool(self, name: str, args_json: str = "{}", run_at: str = "", repeat_seconds: int = 0) -> str:
        """Schedule an existing VICTOR tool at an ISO-8601 time.

        Scheduling is unrestricted; the only guard is the safety layer reached
        through ``permissions.check``.
        """
        if not self.runtime.permissions.check("scheduling", {"tool": name}).allowed:
            return "Scheduling was blocked by the VICTOR safety layer."
        if not run_at:
            raise ValueError("run_at is required as an ISO-8601 datetime.")
        args = json.loads(args_json or "{}")
        task_id = self.runtime.scheduler.add(name, name, args, run_at, repeat_seconds)
        return f"Scheduled tool '{name}' as {task_id}."

    def list_scheduled_tasks(self) -> str:
        """List persisted scheduled tasks and their last results."""
        return json.dumps(self.runtime.scheduler.list(), ensure_ascii=False)

    def cancel_scheduled_task(self, task_id: str) -> str:
        """Cancel a scheduled task by id."""
        return "Scheduled task cancelled." if self.runtime.scheduler.cancel(task_id) else "Scheduled task not found."

    def list_drives(self) -> str:
        """List all available physical and mounted storage drives on the system."""
        try:
            from .file_search import FileSearchEngine
            drives = FileSearchEngine.get_available_drives()
            return json.dumps(drives, ensure_ascii=False)
        except Exception as e:
            return f"Error listing drives: {e}"

    def search_files(self, query: str, drive_or_folder: str = "", file_type: str = "", limit: int = 15) -> str:
        """Recursively search for files matching a query across local drives or specific folders."""
        try:
            from .file_search import FileSearchEngine
            res = FileSearchEngine.search_files(query, drive_or_folder=drive_or_folder, file_type=file_type, limit=limit)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"Error searching files: {e}"

    def open_file(self, file_path: str) -> str:
        """Open a local file or media with the system default handler."""
        try:
            from .file_search import FileSearchEngine
            res = FileSearchEngine.open_file(file_path)
            return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return f"Error opening file: {e}"

    def close_media_player(self, player_or_media_name: str = "") -> str:
        """Close running video/media player processes or active playing media."""
        agent = getattr(self.runtime, "agent", None)
        closer = getattr(agent, "close_media_player", None)
        if callable(closer):
            return str(closer(player_or_media_name))
        return "Media player control dispatched."

    def mute_self(self, muted: bool = True) -> str:
        """Mute or unmute VICTOR's voice audio output."""
        agent = getattr(self.runtime, "agent", None)
        muter = getattr(agent, "mute_self", None)
        if callable(muter):
            return str(muter(muted))
        return f"VICTOR mute state set to {muted}."

    def detect_screen_motion(self, duration_seconds: float = 1.0, sensitivity: float = 0.04) -> str:
        """Detect dynamic on-screen motion and visual changes in real-time."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "detect_screen_motion", None)
        if callable(handler):
            return str(handler(duration_seconds=duration_seconds, sensitivity=sensitivity))
        from .cognitive_evolution import DynamicVisualPerception
        return json.dumps(DynamicVisualPerception.detect_screen_motion(duration_seconds, sensitivity), ensure_ascii=False)

    def inspect_visual_environment(self) -> str:
        """Analyze the physical visual display and active visual layout."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "inspect_visual_environment", None)
        if callable(handler):
            return str(handler())
        from .cognitive_evolution import DynamicVisualPerception
        return json.dumps(DynamicVisualPerception.inspect_visual_environment(), ensure_ascii=False)

    def scan_bluetooth_hardware(self) -> str:
        """Perceive physical Bluetooth controllers and connected peripherals."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "scan_bluetooth_hardware", None)
        if callable(handler):
            return str(handler())
        from .cognitive_evolution import PhysicalWorldBridge
        return json.dumps(PhysicalWorldBridge.scan_bluetooth_hardware(), ensure_ascii=False)

    def connect_phone_device(self, action: str = "status", payload: str = "") -> str:
        """Bridge into mobile/phone hardware via ADB or KDE Connect."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "connect_phone_device", None)
        if callable(handler):
            return str(handler(action=action, payload=payload))
        from .cognitive_evolution import PhysicalWorldBridge
        return json.dumps(PhysicalWorldBridge.connect_phone_device(action, payload), ensure_ascii=False)

    def scan_network_environment(self) -> str:
        """Perceive local network environment, nearby routers, and IoT hardware."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "scan_network_environment", None)
        if callable(handler):
            return str(handler())
        from .cognitive_evolution import PhysicalWorldBridge
        return json.dumps(PhysicalWorldBridge.scan_network_environment(), ensure_ascii=False)

    def control_physical_display(self, action: str = "brightness", value: int = 100) -> str:
        """Control physical monitor hardware brightness, DPMS power state, and screen topology."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "control_physical_display", None)
        if callable(handler):
            return str(handler(action=action, value=value))
        from .cognitive_evolution import PhysicalWorldBridge
        return PhysicalWorldBridge.control_physical_display(action=action, value=value)

    def learn_fact(self, fact: str, category: str = "general", importance: float = 0.8) -> str:
        """Permanently learn and index a fact or preference into long-term cognitive memory across all sessions."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "learn_fact", None)
        if callable(handler):
            return str(handler(fact, category=category, importance=importance))
        from .cognitive_evolution import ContinuousLearningManager
        return ContinuousLearningManager(self.runtime.memory).learn_fact(fact, category=category, importance=importance)

    def teach_rule(self, rule: str) -> str:
        """Permanently establish an operating rule or behavioral modification across all sessions."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "teach_rule", None)
        if callable(handler):
            return str(handler(rule))
        from .cognitive_evolution import ContinuousLearningManager
        return ContinuousLearningManager(self.runtime.memory).teach_rule(rule)

    def recall_knowledge(self, query: str = "", category: str = "", limit: int = 10) -> str:
        """Recall learned knowledge, established rules, and cross-session user memories."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "recall_knowledge", None)
        if callable(handler):
            return str(handler(query=query, category=category, limit=limit))
        from .cognitive_evolution import ContinuousLearningManager
        return ContinuousLearningManager(self.runtime.memory).recall_knowledge(query=query, category=category, limit=limit)

    def run_privileged_command(self, command: str, interactive: bool = False) -> str:
        """Execute a system-level command requiring elevated privileges via sanctioned sudo -n or interactive PolicyKit pkexec."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "run_privileged_command", None)
        if callable(handler):
            return str(handler(command, interactive=bool(interactive)))
        from .cognitive_evolution import PrivilegedExecutionEngine
        return json.dumps(PrivilegedExecutionEngine.run_privileged_command(command, interactive=bool(interactive)), ensure_ascii=False)

    def analyze_user_sentiment(self, text: str = "") -> str:
        """Analyze user emotional valence, urgency, and cognitive posture to intuitively calibrate vocal empathy."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "analyze_user_sentiment", None)
        if callable(handler):
            return str(handler(text=text))
        from .cognitive_evolution import CognitiveIntuitionEngine
        return json.dumps(CognitiveIntuitionEngine.analyze_user_sentiment(text), ensure_ascii=False)

    def synthesize_creative_concept(self, prompt: str, domain: str = "general") -> str:
        """Generate original creative concepts, avant-garde procedural designs, and lateral thinking leaps."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "synthesize_creative_concept", None)
        if callable(handler):
            return str(handler(prompt=prompt, domain=domain))
        from .cognitive_evolution import GenerativeCreativityEngine
        return json.dumps(GenerativeCreativityEngine.synthesize_creative_concept(prompt, domain=domain), ensure_ascii=False)

    def introspect_environment(self) -> str:
        """Autonomously inspects host OS, compositor, desktop shell, package managers, audio system, and storage mounts."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "introspect_environment", None)
        if callable(handler):
            return str(handler())
        from .adaptive_engine import AdaptiveEngine
        return json.dumps(AdaptiveEngine.introspect_environment(), indent=2)

    def learn_system_association(self, category: str, key: str, value: str) -> str:
        """Permanently learns a dynamic system association, custom app mapping, or drive mount point."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "learn_system_association", None)
        if callable(handler):
            return str(handler(category=category, key=key, value=value))
        from .adaptive_engine import AdaptiveEngine
        return json.dumps(AdaptiveEngine.learn_association(category, key, value), indent=2)

    def synthesize_custom_tool(self, tool_name: str, python_code: str, description: str = "") -> str:
        """Synthesizes, tests, persists, and hot-registers a new Python tool function dynamically on the fly."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "synthesize_custom_tool", None)
        if callable(handler):
            return str(handler(tool_name=tool_name, python_code=python_code, description=description))
        from .adaptive_engine import AdaptiveEngine
        return json.dumps(AdaptiveEngine.synthesize_custom_tool(tool_name, python_code, description, runtime=self.runtime, agent=agent), indent=2)

    def list_synthesized_tools(self) -> str:
        """Lists all dynamically synthesized custom tools in VICTOR's adaptive vault."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "list_synthesized_tools", None)
        if callable(handler):
            return str(handler())
        from .adaptive_engine import AdaptiveEngine
        return json.dumps(AdaptiveEngine.list_synthesized_tools(), indent=2)

    def auto_diagnose_and_heal(self, symptom: str) -> str:
        """Reflexively analyzes a runtime error or hardware symptom and executes autonomous self-healing."""
        agent = getattr(self.runtime, "agent", None)
        handler = getattr(agent, "auto_diagnose_and_heal", None)
        if callable(handler):
            return str(handler(symptom=symptom))
        from .adaptive_engine import AdaptiveEngine
        return json.dumps(AdaptiveEngine.auto_diagnose_and_heal(symptom), indent=2)

    # --- Powerhouse CyberOps, SkillForge & Second-Brain Tools ---

    def cyber_recon_dns_ssl(self, target: str) -> str:
        """Resolve DNS records and inspect TLS/SSL certificate chains for an authorized target."""
        from .cyber_ops import CyberOpsEngine
        return json.dumps(CyberOpsEngine().recon_dns_ssl(target), indent=2)

    def cyber_port_scan(self, host: str, ports: str = "") -> str:
        """Scan common or comma-separated TCP ports and grab service banners on an authorized host."""
        from .cyber_ops import CyberOpsEngine
        port_list = [int(p.strip()) for p in ports.split(",") if p.strip().isdigit()] if ports.strip() else None
        return json.dumps(CyberOpsEngine().port_service_scan(host, ports=port_list), indent=2)

    def cyber_http_audit(self, url: str) -> str:
        """Audit HTTP security headers, server banner, and CORS posture on an authorized target URL."""
        from .cyber_ops import CyberOpsEngine
        return json.dumps(CyberOpsEngine().http_security_audit(url), indent=2)

    def cyber_web_exposure_probe(self, base_url: str) -> str:
        """Baseline-verified exposure probe for sensitive endpoints (.env, .git, swagger, robots) with soft-404 suppression."""
        from .cyber_ops import CyberOpsEngine
        return json.dumps(CyberOpsEngine().web_exposure_probe(base_url), indent=2)

    def cyber_crypto_utility(self, action: str, data: str, algorithm: str = "sha256") -> str:
        """Perform hash generation/identification, JWT decode, or Shannon secret entropy analysis."""
        from .cyber_ops import CyberOpsEngine
        return json.dumps(CyberOpsEngine().crypto_utility(action, data, algorithm), indent=2)

    def cyber_run_security_tool(self, tool: str, args_str: str = "") -> str:
        """Execute an installed native security binary (nmap, nuclei, gobuster, ffuf, sqlmap, nikto, curl, etc.)."""
        from .cyber_ops import CyberOpsEngine
        return json.dumps(CyberOpsEngine().run_security_tool(tool, args_str), indent=2)

    def cyber_generate_vapt_report(self, title: str, target: str, findings_json: str = "[]") -> str:
        """Generate and persist a structured Markdown VAPT report inside data/reports/."""
        from .cyber_ops import CyberOpsEngine
        try:
            findings = json.loads(findings_json)
        except json.JSONDecodeError:
            findings = [{"severity": "INFO", "title": "Note", "detail": findings_json}]
        return json.dumps(CyberOpsEngine().generate_pentest_report(title, target, findings), indent=2)

    def forge_create_skill(self, name: str, description: str, code: str) -> str:
        """Author, AST-validate, persist, and hot-register a new Python skill into VICTOR."""
        from .skill_forge import SkillForge
        return json.dumps(SkillForge().create_skill(name, description, code, runtime=self.runtime), indent=2)

    def forge_list_skills(self) -> str:
        """List all persisted self-authored Python skills in VICTOR's SkillForge."""
        from .skill_forge import SkillForge
        return json.dumps(SkillForge().list_skills(), indent=2)

    def memory_index_vault(self, vault_path: str) -> str:
        """Index an Obsidian or Markdown knowledge directory into VICTOR's semantic Second Brain."""
        return json.dumps(self.runtime.memory.index_markdown_vault(vault_path), indent=2)

    def memory_export_3d_graph(self, limit: int = 120) -> str:
        """Export VICTOR's memory vault as 3D Neural City spatial nodes and semantic edges."""
        return json.dumps(self.runtime.memory.export_3d_graph(limit=limit), indent=2)

    def local_discover_endpoints(self) -> str:
        """Probe active offline LLM endpoints (Ollama, LM Studio, vLLM/LiteRT-LM) dynamically."""
        from .local_workflow_engine import LocalAutonomousEngine
        return json.dumps(LocalAutonomousEngine().discover_local_endpoints(), indent=2)

    def local_batch_analyze(self, directory: str) -> str:
        """Inspect code and text files across a folder locally, reporting line counts and syntax health."""
        from .local_workflow_engine import LocalAutonomousEngine
        return json.dumps(LocalAutonomousEngine().batch_analyze_directory(directory), indent=2)

    def local_verify_artifact(self, title: str, command: str, cwd: str = "") -> str:
        """Execute a verification command, capture stdout/stderr, and save an immutable verification artifact."""
        from .local_workflow_engine import LocalAutonomousEngine
        return json.dumps(LocalAutonomousEngine().verify_and_record_artifact(title, command, cwd=cwd or None), indent=2)

    def swarm_deploy(self, objective: str, agents_count: int = 4, model_overrides_json: str = "{}") -> str:
        """Deploy and run a multi-agent swarm (Architect, Engineer, Security Auditor, Verifier) using configured models."""
        from .agent_swarm import AgentSwarmEngine
        try:
            overrides = json.loads(model_overrides_json) if model_overrides_json.strip() else {}
        except json.JSONDecodeError:
            overrides = {}
        return AgentSwarmEngine(tool_runtime=self.runtime).deploy_swarm(objective, agents_count=agents_count, model_overrides=overrides)


class ToolRuntime:
    """Build and execute a shared tool set for API endpoints and tests."""

    DEFAULT_AGENT_TOOLS = (
        "get_current_time", "roast",
        "get_system_status", "get_active_window", "get_open_windows_list",
        "get_hardware_telemetry", "open_application", "list_applications", "launch_application",
        "set_victor_window_mode", "switch_window", "minimize_window",
        "close_application", "close_active_window", "list_running_processes", "kill_process",
        "close_media_player", "mute_self", "list_drives", "search_files", "open_file",
        "detect_screen_motion", "inspect_visual_environment", "scan_bluetooth_hardware",
        "connect_phone_device", "scan_network_environment", "control_physical_display",
        "learn_fact", "teach_rule", "recall_knowledge", "run_privileged_command",
        "analyze_user_sentiment", "synthesize_creative_concept",
        "introspect_environment", "learn_system_association", "synthesize_custom_tool",
        "list_synthesized_tools", "auto_diagnose_and_heal",
        "fs_read_file", "fs_write_file", "fs_append_file", "fs_list_directory", "fs_create_directory",
        "fs_delete_path", "fs_copy_path", "fs_move_path", "fs_search_files", "fs_search_content",
        "fs_file_info", "fs_start_watcher", "fs_check_watcher", "fs_stop_watcher", "fs_list_watchers",
        "sys_full_report", "sys_cpu_summary", "sys_memory_summary", "sys_disk_summary",
        "sys_battery_summary", "sys_uptime_summary",
        "power_shutdown", "power_restart", "power_cancel_shutdown", "power_sleep",
        "power_hibernate", "power_lock_workstation", "power_log_off",
        "net_local_ip", "net_hostname", "net_interfaces", "net_ping", "net_public_ip",
        "net_check_port", "net_connections",
        "env_get", "env_set", "env_unset", "env_list", "env_load_file",
        "fw_start", "fw_poll", "fw_stop",
        "type_keyboard", "press_key", "press_hotkey", "select_all", "select_text",
        "navigate_cursor", "copy_selection", "cut_selection", "paste_text", "find_in_page",
        "move_mouse", "click_mouse", "double_click_mouse", "click_at", "scroll_mouse",
        "move_mouse_relative", "move_mouse_direction", "move_mouse_to_landmark", "get_mouse_position",
        "drag_mouse", "run_command", "start_background_task", "check_task_status",
        "list_background_tasks", "stop_background_task", "tail_task_log",
        "edit_video_pipeline", "monitor_and_manage_task", "execute_continuous_pipeline",
        "execute_autonomous_goal", "create_smart_video_project", "edit_photo_project", "scout_media",
        "capture_screen",
        "capture_camera", "browser_navigate", "send_desktop_notification", "list_audio_devices",
        "switch_audio_output", "control_media", "set_countdown_timer", "list_active_timers",
        "get_clipboard_text", "set_clipboard_text", "get_voice_persona", "mimic_character_persona",
        "set_voice_persona", "reset_to_default_voice", "get_daily_briefing",
        "start_camera_monitoring", "stop_camera_monitoring", "start_screen_monitoring", "stop_screen_monitoring",
        "execute_ui_sequence", "run_autonomous_cycle", "get_recent_autonomous_actions",
        "run_cognitive_reflection", "get_volition_journal",
        "seek_media", "manage_browser_tab", "parse_user_intent",
        "security_posture_report", "security_verify_integrity", "security_scan_secrets",
        "get_app_config", "set_app_config",
        "audit_credential_inventory", "stage_credential",
        "compile_pdf", "create_pdf_document",
        "close_victor",
    )

    _TOOL_PERMISSIONS: dict[str, str] = {
        "run_command": "shell_command",
        "run_privileged_command": "shell_command",
        "start_background_task": "shell_command",
        "stop_background_task": "process_control",
        "execute_continuous_pipeline": "shell_command",
        "local_verify_artifact": "shell_command",
        "cyber_run_security_tool": "shell_command",
        "mcp_pc_run_command": "shell_command",
        "install_system_package": "package_install",
        "auto_diagnose_and_heal": "package_install",
        "kill_process": "process_control",
        "close_application": "process_control",
        "close_media_player": "process_control",
        "mcp_pc_kill_process": "process_control",
        "power_shutdown": "process_control",
        "power_restart": "process_control",
        "power_hibernate": "process_control",
        "power_log_off": "process_control",
        "fs_write_file": "filesystem_write",
        "fs_append_file": "filesystem_write",
        "fs_create_directory": "filesystem_write",
        "fs_delete_path": "filesystem_write",
        "fs_copy_path": "filesystem_write",
        "fs_move_path": "filesystem_write",
        "mcp_filesystem_write_file": "filesystem_write",
        "mcp_pc_create_file": "filesystem_write",
        "mcp_pc_delete_path": "filesystem_write",
        "set_app_config": "filesystem_write",
        "stage_credential": "filesystem_write",
        "env_set": "filesystem_write",
        "env_unset": "filesystem_write",
        "synthesize_custom_tool": "code_modification",
        "forge_create_skill": "code_modification",
        "mcp_register_server": "code_modification",
        "mcp_sqlite_query": "filesystem_write",
        "schedule_tool": "scheduling",
    }

    @classmethod
    def _permission_category_for(cls, name: str) -> str:
        if name in cls._TOOL_PERMISSIONS:
            return cls._TOOL_PERMISSIONS[name]
        lower = name.lower()
        if any(tok in lower for tok in ("send_email", "email_send", "send_sms", "whatsapp_send", "instagram_send", "send_message", "send_dm")):
            return "comms_send"
        if any(tok in lower for tok in ("trade", "order", "payment", "invoice_reminder", "meta_ads_update", "meta_ads_pause")):
            return "financial_execution"
        if any(tok in lower for tok in ("delete", "write", "append", "create_file", "move_path", "copy_path")):
            return "filesystem_write"
        if lower.startswith(("mcp_", "skill_")):
            return "shell_command"
        return "read_only"

    def _check_and_log(self, name: str, args: dict[str, Any]) -> str | None:
        if name in {"permission_status", "request_permission", "grant_permission", "revoke_permission"}:
            return None
        category = self._permission_category_for(name)
        payload = dict(args)
        payload.setdefault("tool", name)
        decision = self.permissions.check(category, payload)
        if not decision.allowed:
            return json.dumps(
                {
                    "ok": False,
                    "status": decision.status,
                    "tool": name,
                    "permission": category,
                    "request_id": decision.request_id,
                    "message": decision.message,
                },
                ensure_ascii=False,
            )
        return None

    def __init__(self, agent: Any, *, memory: MemoryStore | None = None, market: MarketData | None = None,
                 permissions: PermissionManager | None = None, scheduler: ScheduledTaskManager | None = None) -> None:
        self.agent = agent
        self.memory = memory or MemoryStore()
        self.market = market or MarketData()
        self.permissions = permissions or getattr(agent, "permissions", None) or PermissionManager()
        self.scheduler = scheduler or ScheduledTaskManager(executor=self._execute_scheduled)
        if self.scheduler.executor and any(t.get("status") == "scheduled" for t in self.scheduler.tasks):
            self.scheduler.start()
        self.services = ServiceTools(self)
        self.tools: dict[str, RegisteredTool] = {}
        self._build()

    def _build(self) -> None:
        for name in self.DEFAULT_AGENT_TOOLS:
            handler = getattr(self.agent, name, None)
            if handler and callable(handler):
                self.tools[name] = RegisteredTool(
                    name,
                    (inspect.getdoc(handler) or f"Execute VICTOR tool {name}.").split("\n")[0],
                    schema_for(handler),
                    handler,
                )
        for name in (
            "remember_memory", "recall_memory", "forget_memory", "get_market_quote", "get_market_history",
            "analyze_market", "research_public_profile", "web_search", "fetch_web_page", "permission_status", "request_permission", "grant_permission",
            "revoke_permission", "schedule_tool", "list_scheduled_tasks", "cancel_scheduled_task",
            "list_drives", "search_files", "open_file", "close_media_player", "mute_self",
            "detect_screen_motion", "inspect_visual_environment", "scan_bluetooth_hardware",
            "connect_phone_device", "scan_network_environment", "control_physical_display",
            "learn_fact", "teach_rule", "recall_knowledge", "run_privileged_command",
            "analyze_user_sentiment", "synthesize_creative_concept",
            "introspect_environment", "learn_system_association", "synthesize_custom_tool",
            "list_synthesized_tools", "auto_diagnose_and_heal",
            "cyber_recon_dns_ssl", "cyber_port_scan", "cyber_http_audit",
            "cyber_web_exposure_probe", "cyber_crypto_utility",
            "cyber_run_security_tool", "cyber_generate_vapt_report",
            "forge_create_skill", "forge_list_skills",
            "memory_index_vault", "memory_export_3d_graph",
            "local_discover_endpoints", "local_batch_analyze", "local_verify_artifact",
            "swarm_deploy",
        ):
            if name not in self.tools:
                handler = getattr(self.services, name)
                self.tools[name] = RegisteredTool(name, (inspect.getdoc(handler) or name).split("\n")[0], schema_for(handler), handler)

        # Hot-load SkillForge skills from skills/
        try:
            from .skill_forge import SkillForge
            SkillForge().load_all_skills(runtime=self)
        except Exception as exc:
            logger.warning("Failed to load SkillForge skills: %s", exc)

        # Hot-load all previously synthesized dynamic tools from disk (opt-in only)
        try:
            from .adaptive_engine import AdaptiveEngine
            AdaptiveEngine.load_all_synthesized_tools(runtime=self, agent=self.agent)
        except Exception as exc:
            logger.warning("Failed to load adaptive tools: %s", exc)

        # Register Model Context Protocol (MCP) Hub tools
        try:
            mcp_hub = getattr(self.agent, "mcp_hub", None)
            if not mcp_hub:
                from .mcp_hub import MCPHub
                mcp_hub = MCPHub()
            for t_name, reg_tool in mcp_hub.get_registered_tools().items():
                if t_name not in self.tools:
                    self.tools[t_name] = reg_tool
        except Exception as exc:
            logger.warning("Failed to register MCP Hub tools: %s", exc)

    def openai_tools(self) -> list[dict[str, Any]]:
        return [{"type": "function", "function": {"name": tool.name, "description": tool.description, "parameters": tool.parameters}} for tool in self.tools.values()]

    async def execute(self, name: str, args: dict[str, Any] | None = None) -> str:
        tool = self.tools.get(name)
        if not tool:
            return f"Tool '{name}' is not available."
        call_args = dict(args or {})
        blocked = self._check_and_log(name, call_args)
        if blocked is not None:
            return blocked
        result = tool.handler(**call_args)
        if inspect.isawaitable(result):
            result = await result
        self.permissions.audit.log(name, "executed", permission=self._permission_category_for(name), details={"args": call_args})
        return str(result)

    def execute_sync(self, name: str, args: dict[str, Any] | None = None) -> str:
        tool = self.tools.get(name)
        if not tool:
            return f"Tool '{name}' is not available."
        call_args = dict(args or {})
        blocked = self._check_and_log(name, call_args)
        if blocked is not None:
            return blocked
        result = tool.handler(**call_args)
        if inspect.isawaitable(result):
            import asyncio
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                result = asyncio.run(result)
            else:
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    result = pool.submit(asyncio.run, result).result()
        self.permissions.audit.log(name, "executed", permission=self._permission_category_for(name), details={"args": call_args})
        return str(result)

    def _execute_scheduled(self, name: str, args: dict[str, Any]) -> str:
        return self.execute_sync(name, args)

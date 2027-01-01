"""Dynamic tool routing and async parallel cancellable tool execution."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable


CORE_VICTOR_TOOLS: tuple[str, ...] = (
    "get_current_time",
    "enable_tool_group",
    "capture_screen",
    "start_screen_monitoring",
    "stop_screen_monitoring",
    "capture_camera",
    "start_camera_monitoring",
    "stop_camera_monitoring",
    "click_at",
    "click_mouse",
    "double_click_mouse",
    "move_mouse",
    "move_mouse_relative",
    "scroll_mouse",
    "drag_mouse",
    "type_keyboard",
    "press_key",
    "press_hotkey",
    "paste_text",
    "find_in_page",
    "execute_ui_sequence",
    "open_application",
    "switch_window",
    "minimize_window",
    "close_application",
    "close_active_window",
    "get_active_window",
    "list_open_windows_list",
    "set_victor_window_mode",
    "manage_browser_tab",
    "browser_navigate",
    "web_search",
    "fetch_web_page",
    "search_files",
    "open_file",
    "fs_read_file",
    "fs_write_file",
    "fs_list_directory",
    "fs_delete_path",
    "run_command",
    "start_background_task",
    "check_task_status",
    "list_background_tasks",
    "stop_background_task",
    "get_system_status",
    "mute_self",
    "hibernate",
    "sleep_for",
    "learn_fact",
    "recall_knowledge",
    "save_note",
    "list_notes",
    "set_countdown_timer",
    "send_desktop_notification",
    "close_victor",
)

TOOL_GROUPS: dict[str, tuple[str, ...]] = {
    "media": (
        "control_media", "seek_media", "close_media_player", "list_audio_devices",
        "switch_audio_output", "play_sound_effect", "create_smart_video_project",
        "edit_video_pipeline", "edit_photo_project", "scout_media",
    ),
    "files_extended": (
        "list_drives", "fs_append_file", "fs_create_directory", "fs_copy_path",
        "fs_move_path", "fs_search_files", "fs_search_content", "fs_file_info",
        "fs_start_watcher", "fs_check_watcher", "fs_stop_watcher", "fs_list_watchers",
        "fw_start", "fw_poll", "fw_stop", "compile_pdf", "create_pdf_document",
    ),
    "system_deep": (
        "get_hardware_telemetry", "list_running_processes", "kill_process",
        "sys_full_report", "sys_cpu_summary", "sys_memory_summary", "sys_disk_summary",
        "sys_battery_summary", "sys_uptime_summary", "power_shutdown", "power_restart",
        "power_cancel_shutdown", "power_sleep", "power_hibernate", "power_lock_workstation",
        "power_log_off", "net_local_ip", "net_hostname", "net_interfaces", "net_ping",
        "net_public_ip", "net_check_port", "net_connections", "scan_network_environment",
        "scan_bluetooth_hardware", "control_physical_display", "install_system_package",
        "env_get", "env_set", "env_unset", "env_list", "env_load_file", "get_app_config",
        "set_app_config", "tail_task_log", "monitor_and_manage_task",
    ),
    "comms": (
        "email_fetch_unread", "email_search", "email_send", "email_status",
        "whatsapp_send_message", "whatsapp_get_recent_messages", "whatsapp_status",
        "instagram_get_conversations", "instagram_send_dm", "instagram_status",
        "mobile_send_alert", "mobile_status", "aster_phone_status",
        "aster_fetch_notifications", "aster_send_sms", "aster_read_recent_sms",
        "aster_adb_tunnel", "connect_phone_device",
    ),
    "workspace": (
        "google_workspace_status", "gdrive_search_files", "gdrive_read_file",
        "gdrive_upload_file", "gcalendar_list_events", "gcalendar_create_event",
        "gdocs_create_or_append", "gsheets_append_row", "sync_workspace_storage",
        "get_workspace_storage_mesh_status", "get_daily_briefing", "research_topic",
        "get_live_weather", "get_clipboard_text", "set_clipboard_text",
        "select_all", "select_text", "navigate_cursor", "copy_selection", "cut_selection",
    ),
    "security": (
        "security_posture_report", "security_verify_integrity", "security_scan_secrets",
        "audit_credential_inventory", "stage_credential", "run_privileged_command",
        "generate_password",
    ),
    "cognitive": (
        "teach_rule", "execute_autonomous_goal", "execute_continuous_pipeline",
        "run_autonomous_cycle", "get_recent_autonomous_actions", "run_cognitive_reflection",
        "get_volition_journal", "propose_advancement_strategy", "synthesize_novel_workflow",
        "list_active_strategies", "analyze_user_sentiment", "synthesize_creative_concept",
        "introspect_environment", "learn_system_association", "manage_local_llms",
        "locate_ai_models_and_weights", "query_local_llm", "switch_ai_provider",
        "auto_diagnose_and_heal", "synthesize_custom_tool", "list_synthesized_tools",
        "share_to_antigravity", "read_from_antigravity", "parse_user_intent",
        "detect_screen_motion", "inspect_visual_environment", "list_active_timers",
        "guided_focus_session", "move_mouse_direction", "move_mouse_to_landmark",
        "get_mouse_position", "hold_key", "execute_game_macro",
    ),
    "voice_and_fun": (
        "set_voice_persona", "set_default_voice_persona", "reset_to_default_voice",
        "set_voice_effects", "get_voice_persona", "mimic_character_persona",
        "create_custom_voice_persona", "play_synth_melody", "compose_funny_song",
        "roll_dice", "flip_coin", "tell_story", "generate_story_prompt", "generate_npc",
        "narrate_scene_event", "tell_joke", "roast", "roast_target",
        "standup_comedy_routine", "rap_battle", "play_trivia", "get_fun_fact",
        "ask_riddle", "calculate_math", "motivational_speech", "tactical_breathing_reset",
    ),
    "overlay": (
        "overlay_point", "overlay_draw", "overlay_note", "overlay_cursor", "overlay_clear",
    ),
    "dot": (
        "dot_ask_question", "dot_add_goal", "dot_list_goals",
    ),
    "grounding": (
        "os_find_element", "os_snapshot_ui", "os_grounding_status",
    ),
    "intelligence": (
        "plan_autonomous_mission", "list_builtin_skills", "run_builtin_skill",
        "list_autonomous_domains", "get_victor_briefing", "set_autonomy_mode",
        "save_workflow", "list_workflows", "replay_workflow", "get_performance_telemetry",
    ),
    "plugins": (
        "list_plugins", "toggle_plugin", "set_plugin_policy", "analyze_and_respond_event", "list_mcp_servers",
    ),
}

_GROUP_KEYWORDS: dict[str, tuple[str, ...]] = {
    "media": ("video", "movie", "music", "song", "audio", "speaker", "headphone", "volume", "photo", "ffmpeg", "seek", "vlc", "storyboard", "editing", "shorts", "reels", "youtube", "caption"),
    "files_extended": ("drive", "pdf", "document", "markdown", "latex", "watch", "copy", "move", "zip", "archive"),
    "system_deep": ("cpu", "ram", "gpu", "battery", "disk", "kill", "process", "shutdown", "restart", "network", "ping", "port", "bluetooth", "install", "env", "config", "systemd", "cron"),
    "comms": ("email", "mail", "gmail", "whatsapp", "instagram", "dm", "sms", "text", "phone", "telegram", "notify", "aster"),
    "workspace": ("gdrive", "google drive", "calendar", "event", "docs", "sheets", "briefing", "weather", "clipboard", "research", "marketing", "seo", "campaign", "funnel"),
    "security": ("security", "cyber", "cybersecurity", "secret", "audit", "credential", "password", "sudo", "privileged", "integrity", "posture", "harden", "hardening", "tls", "owasp", "vapt"),
    "cognitive": ("goal", "autonomous", "strategy", "workflow", "ollama", "local llm", "reflect", "rule", "game", "macro"),
    "voice_and_fun": ("voice", "persona", "optimus", "goku", "naruto", "luffy", "joke", "roast", "story", "sing", "rap", "trivia", "riddle", "dice", "math"),
    "overlay": ("point", "circle", "arrow", "highlight", "annotate", "draw", "note", "overlay", "cursor"),
    "dot": ("dot", "clarify", "track goal", "follow up", "ongoing", "autonomy", "briefing"),
    "grounding": ("accessibility", "button", "ui tree", "element", "uia", "at-spi", "ocr", "inspect window"),
    "intelligence": ("plan", "decompose", "mission", "skill", "playbook", "marketing", "digital marketing", "roas", "cpa", "ltv", "mrr", "arr", "runway", "business", "growth", "storyboard", "hardening", "checklist", "briefing", "autonomy", "big orb", "mini orb"),
    "plugins": ("plugin", "plugins", "mcp", "youtube", "shopify", "woocommerce", "tiktok", "twitch", "stripe", "quickbooks", "hubspot", "slack", "discord", "notion", "airtable", "github", "linear", "jira", "cloudflare", "vercel", "wordpress", "auto respond", "auto analyze", "auto reply", "connect app"),
}

_UI_INPUT_TOOLS = frozenset({
    "click_at", "click_mouse", "double_click_mouse", "move_mouse", "move_mouse_relative",
    "move_mouse_direction", "move_mouse_to_landmark", "scroll_mouse", "drag_mouse",
    "type_keyboard", "press_key", "press_hotkey", "hold_key", "paste_text",
    "select_all", "select_text", "navigate_cursor", "copy_selection", "cut_selection",
    "execute_ui_sequence", "execute_game_macro", "switch_window", "manage_browser_tab",
})


class ToolRouter:
    """Routes a lean subset of relevant tools per session instead of shipping 258 schemas."""

    def __init__(self, max_tools: int | None = None) -> None:
        env_max = os.getenv("VICTOR_MAX_LIVE_TOOLS", "").strip()
        try:
            configured = int(max_tools if max_tools is not None else (env_max or "40"))
        except ValueError:
            configured = 40
        self.max_tools = max(12, configured)
        self.enabled_groups: set[str] = set()
        self.send_all = os.getenv("VICTOR_ALL_TOOLS", "").strip() == "1"

    def available_groups(self) -> list[str]:
        return [*TOOL_GROUPS.keys(), "mcp", "revenue"]

    def enable_group(self, group_name: str) -> tuple[bool, str]:
        g = (group_name or "").strip().lower()
        if g in TOOL_GROUPS or g in {"mcp", "revenue", "all"}:
            if g == "all":
                self.send_all = True
            else:
                self.enabled_groups.add(g)
            return True, f"Tool group '{g}' enabled."
        return False, f"Unknown tool group '{group_name}'. Available: {', '.join(self.available_groups())}"

    def infer_groups(self, context_text: str) -> list[str]:
        low = (context_text or "").lower()
        matched: list[str] = []
        if not low:
            return matched
        for group, kws in _GROUP_KEYWORDS.items():
            if any(kw in low for kw in kws):
                matched.append(group)
        return matched

    def select_tools(
        self,
        available: dict[str, Callable[..., Any]],
        *,
        context_text: str = "",
        mcp_tools: list[Callable[..., Any]] | None = None,
        revenue_tools: list[Callable[..., Any]] | None = None,
    ) -> list[Callable[..., Any]]:
        """Select a deduplicated, bounded list of callable tools for Live connect."""
        if self.send_all:
            seen: set[str] = set()
            out: list[Callable[..., Any]] = []
            for fn in list(available.values()) + list(mcp_tools or ()) + list(revenue_tools or ()):
                name = getattr(fn, "__name__", "")
                if name and name not in seen:
                    seen.add(name)
                    out.append(fn)
            return out

        selected_names: list[str] = []
        seen_names: set[str] = set()

        def _add_name(name: str) -> None:
            if name in available and name not in seen_names:
                seen_names.add(name)
                selected_names.append(name)

        # Always keep the lean core VICTOR tools first, reserving space if groups are active
        active_groups = list(dict.fromkeys([*self.enabled_groups, *self.infer_groups(context_text)]))
        core_budget = self.max_tools if not active_groups else max(24, self.max_tools - 12)
        for name in CORE_VICTOR_TOOLS:
            if len(selected_names) >= core_budget:
                break
            _add_name(name)

        # Always include enable_tool_group so the model can pull extra domains on demand
        _add_name("enable_tool_group")

        # Pull domain tools for enabled/matched groups up to max_tools
        out_funcs: list[Callable[..., Any]] = []
        for group in active_groups:
            for name in TOOL_GROUPS.get(group, ()):
                if len(selected_names) >= self.max_tools:
                    break
                _add_name(name)

        out_funcs.extend(available[n] for n in selected_names if n in available)

        # Optional MCP/revenue tools only when explicitly enabled as groups
        if "mcp" in active_groups and mcp_tools:
            for fn in mcp_tools:
                if len(out_funcs) >= self.max_tools + 16:
                    break
                name = getattr(fn, "__name__", "")
                if name and name not in seen_names:
                    seen_names.add(name)
                    out_funcs.append(fn)
        if "revenue" in active_groups and revenue_tools:
            for fn in revenue_tools:
                if len(out_funcs) >= self.max_tools + 16:
                    break
                name = getattr(fn, "__name__", "")
                if name and name not in seen_names:
                    seen_names.add(name)
                    out_funcs.append(fn)

        return out_funcs


@dataclass(frozen=True)
class ToolExecutionRecord:
    call_id: str
    name: str
    ok: bool
    status: str
    duration_ms: float
    payload: dict[str, Any]


class AsyncToolDispatcher:
    """Runs tool calls concurrently outside the receive loop with ActionGuard + cancellation.

    UI mouse/keyboard tools share a dedicated serialization lock so parallel
    turns never fight over the pointer, while I/O tools run genuinely in parallel.
    """

    def __init__(
        self,
        resolver: Callable[[str], Callable[..., Any] | None],
        *,
        permissions: Any | None = None,
        permission_category_fn: Callable[[str], str] | None = None,
        audit: Any | None = None,
        concurrency_limit: int = 6,
        on_tool_start: Callable[[str, dict[str, Any]], None] | None = None,
        on_tool_finish: Callable[[ToolExecutionRecord], None] | None = None,
        on_ui_activity: Callable[[], None] | None = None,
    ) -> None:
        self.resolver = resolver
        self.permissions = permissions
        self.permission_category_fn = permission_category_fn
        self.audit = audit
        self.on_tool_start = on_tool_start
        self.on_tool_finish = on_tool_finish
        self.on_ui_activity = on_ui_activity
        self.input_arbiter: Any | None = None
        self.safeguard: Any | None = None
        self._sem = asyncio.Semaphore(max(1, int(concurrency_limit)))
        self._ui_lock = asyncio.Lock()
        self._inflight: set[asyncio.Task[Any]] = set()
        self._metrics: list[tuple[str, bool, float]] = []

    def _check_guard(self, name: str, args: dict[str, Any]) -> dict[str, Any] | None:
        if name in {"permission_status", "request_permission", "grant_permission", "revoke_permission", "enable_tool_group"}:
            return None

        # Tier-1 / Tier-2 pre-action safeguard monitor
        safeguard_review: Any | None = None
        if self.safeguard is not None:
            verdict = self.safeguard.evaluate(name, args)
            if verdict.decision == "block":
                return {
                    "ok": False,
                    "status": "safety_blocked",
                    "tool": name,
                    "risk_level": verdict.risk_level,
                    "risk_score": verdict.risk_score,
                    "message": "; ".join(verdict.reasons) or "Blocked by safeguard policy.",
                    "error": "; ".join(verdict.reasons) or "Blocked by safeguard policy.",
                }
            if verdict.decision == "review_pause":
                safeguard_review = verdict
                if self.permissions is None:
                    return {
                        "ok": False,
                        "status": "approval_required",
                        "tool": name,
                        "risk_level": verdict.risk_level,
                        "risk_score": verdict.risk_score,
                        "message": "; ".join(verdict.reasons) or "Review pause required.",
                        "error": "; ".join(verdict.reasons) or "Review pause required.",
                    }

        if self.permissions is None:
            return None
        category = (
            self.permission_category_fn(name)
            if callable(self.permission_category_fn)
            else "read_only"
        )
        payload = dict(args)
        payload.setdefault("tool", name)
        decision = self.permissions.check(category, payload)
        if not decision.allowed:
            return {
                "ok": False,
                "status": decision.status,
                "tool": name,
                "permission": category,
                "request_id": decision.request_id,
                "message": decision.message,
                "error": decision.message,
            }
        if safeguard_review is not None:
            reason = "; ".join(safeguard_review.reasons) or "Safeguard review required."
            req_id = None
            if hasattr(self.permissions, "request_approval"):
                try:
                    req = self.permissions.request_approval(
                        category,
                        f"Review Pause: {name}",
                        reason,
                        details={"tool": name, "args": args, "risk_score": safeguard_review.risk_score},
                        risk_level=safeguard_review.risk_level,
                    )
                    req_id = getattr(getattr(req, "card", None), "request_id", None) or getattr(req, "request_id", None)
                except Exception:
                    req_id = None
            return {
                "ok": False,
                "status": "approval_required",
                "tool": name,
                "permission": category,
                "risk_level": safeguard_review.risk_level,
                "risk_score": safeguard_review.risk_score,
                "request_id": req_id,
                "message": reason,
                "error": reason,
            }
        return None

    async def execute_one(self, call_id: str, name: str, args: dict[str, Any] | None = None) -> ToolExecutionRecord:
        t0 = time.monotonic()
        clean_args = dict(args or {})
        if callable(self.on_tool_start):
            try:
                self.on_tool_start(name, clean_args)
            except Exception:
                pass

        # 1. Permission / safety gate before running anything
        blocked = self._check_guard(name, clean_args)
        if blocked is not None:
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=False,
                status=str(blocked.get("status", "blocked")),
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload=blocked,
            )
            self._emit_finish(rec)
            return rec

        func = self.resolver(name)
        if func is None:
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=False,
                status="not_found",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload={"error": f"Tool '{name}' not found"},
            )
            self._emit_finish(rec)
            return rec

        is_ui = name in _UI_INPUT_TOOLS
        if is_ui and self.input_arbiter is not None and getattr(self.input_arbiter, "is_paused", False):
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=False,
                status="paused_user_control",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload={"error": "Paused — user currently has mouse/keyboard control. Resume before sending UI actions."},
            )
            self._emit_finish(rec)
            return rec
        if is_ui:
            if self.input_arbiter is not None and hasattr(self.input_arbiter, "mark_synthetic_input"):
                self.input_arbiter.mark_synthetic_input(0.45)
            if callable(self.on_ui_activity):
                try:
                    self.on_ui_activity()
                except Exception:
                    pass

        async def _invoke() -> Any:
            if inspect.iscoroutinefunction(func):
                return await func(**clean_args)
            res = await asyncio.to_thread(func, **clean_args)
            if inspect.isawaitable(res):
                return await res
            return res

        try:
            async with self._sem:
                if is_ui:
                    async with self._ui_lock:
                        result = await _invoke()
                else:
                    result = await _invoke()
            if self.audit is not None:
                try:
                    cat = self.permission_category_fn(name) if callable(self.permission_category_fn) else None
                    self.audit.log(name, "executed", permission=cat, details={"args": clean_args})
                except Exception:
                    pass
            payload = {"result": result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)}
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=True,
                status="executed",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload=payload,
            )
        except asyncio.CancelledError:
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=False,
                status="cancelled",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload={"error": f"Tool '{name}' cancelled by user interruption."},
            )
            self._emit_finish(rec)
            raise
        except Exception as exc:
            rec = ToolExecutionRecord(
                call_id=call_id,
                name=name,
                ok=False,
                status="error",
                duration_ms=(time.monotonic() - t0) * 1000.0,
                payload={"error": str(exc)},
            )

        self._emit_finish(rec)
        return rec

    def _emit_finish(self, rec: ToolExecutionRecord) -> None:
        self._metrics.append((rec.name, rec.ok, float(rec.duration_ms)))
        if len(self._metrics) > 200:
            self._metrics = self._metrics[-200:]
        if callable(self.on_tool_finish):
            try:
                self.on_tool_finish(rec)
            except Exception:
                pass

    def latency_summary(self) -> dict[str, Any]:
        """Return p50/p95 latency (ms) and success rate across the last 200 tool executions."""
        if not self._metrics:
            return {"count": 0, "success_rate_pct": 100.0, "p50_ms": 0.0, "p95_ms": 0.0, "slowest_tool": ""}
        durs = sorted(d for _, _, d in self._metrics)
        n = len(durs)
        ok_n = sum(1 for _, ok, _ in self._metrics if ok)
        p50 = durs[int((n - 1) * 0.50)]
        p95 = durs[int((n - 1) * 0.95)]
        slowest = max(self._metrics, key=lambda item: item[2])[0]
        return {
            "count": n,
            "success_rate_pct": round((ok_n / n) * 100.0, 1),
            "p50_ms": round(p50, 2),
            "p95_ms": round(p95, 2),
            "slowest_tool": slowest,
        }

    def dispatch_batch(
        self,
        calls: list[tuple[str, str, dict[str, Any]]],
        send_response: Callable[[list[ToolExecutionRecord]], Any],
    ) -> asyncio.Task[None]:
        """Schedule a batch of tool calls in parallel without blocking the caller loop."""

        async def _runner() -> None:
            try:
                records = await asyncio.gather(
                    *(self.execute_one(cid, name, args) for cid, name, args in calls),
                    return_exceptions=False,
                )
                await send_response(list(records))
            except asyncio.CancelledError:
                return
            except Exception as exc:
                print(f"[AsyncToolDispatcher] Batch dispatch error: {exc}")

        task = asyncio.create_task(_runner())
        self._inflight.add(task)
        task.add_done_callback(self._inflight.discard)
        return task

    async def cancel_all(self) -> int:
        """Cancel all in-flight tool tasks (e.g. emergency stop or barge-in abort)."""
        tasks = list(self._inflight)
        if not tasks:
            return 0
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._inflight.clear()
        return len(tasks)

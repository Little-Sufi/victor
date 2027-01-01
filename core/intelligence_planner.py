"""VICTOR Self-Thinking Autonomous Domain Planner & Critic Engine.

Combines VICTOR multi-domain orchestration, real-time live computer
execution, and Dot-style proactive clarifying questions — while keeping every
high-impact action behind explicit permission / Review Pause gates.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DomainSpec:
    id: str
    name: str
    badge: str
    guarded: bool
    desc: str
    prompt: str
    tool_groups: tuple[str, ...]
    default_skill: str
    keywords: tuple[str, ...]


DOMAIN_SPECS: tuple[DomainSpec, ...] = (
    DomainSpec(
        id="system_automation",
        name="System Automation",
        badge="Active",
        guarded=False,
        desc="OS control, scheduled workflows, files, builds, and health diagnostics.",
        prompt="Plan a safe system automation workflow to inspect health, clean temp caches, and summarize active tasks",
        tool_groups=("system_deep", "files_extended", "grounding"),
        default_skill="skill_system_automation_playbook",
        keywords=("automate", "cron", "systemd", "backup", "script", "workflow", "cpu", "ram", "disk", "file", "folder", "install", "service", "daemon", "process", "schedule", "batch", "desktop"),
    ),
    DomainSpec(
        id="cybersecurity_defense",
        name="Cyber Defense",
        badge="Gated",
        guarded=True,
        desc="Authorized recon, TLS/HTTP header audits, secret scans, hardening, VAPT reports.",
        prompt="Plan an authorized defensive security audit for my local host and open services",
        tool_groups=("security", "system_deep"),
        default_skill="skill_cyber_defense_checklist",
        keywords=("security", "cyber", "audit", "harden", "hardening", "tls", "ssl", "header", "vulnerability", "cve", "secret", "firewall", "port", "pentest", "vapt", "owasp", "integrity", "log", "siem", "compliance"),
    ),
    DomainSpec(
        id="video_media_studio",
        name="Video & Media Studio",
        badge="Active",
        guarded=False,
        desc="Storyboards, retention pacing, captions, and ffmpeg editing/rendering specs.",
        prompt="Create a 60-second vertical video storyboard and ffmpeg edit timeline with captions and audio leveling",
        tool_groups=("media", "files_extended"),
        default_skill="skill_video_production_director",
        keywords=("video", "edit", "editing", "render", "ffmpeg", "youtube", "shorts", "reels", "tiktok", "storyboard", "script", "thumbnail", "caption", "subtitle", "audio", "podcast", "photo", "color grade", "animation", "clip", "scene"),
    ),
    DomainSpec(
        id="digital_marketing",
        name="Digital Marketing",
        badge="Active",
        guarded=False,
        desc="ROAS/CPA/LTV:CAC math, A/B hooks, funnels, SEO briefs, and launch calendars.",
        prompt="Build a digital marketing campaign plan with funnel KPIs, A/B hooks, and SEO content calendar",
        tool_groups=("workspace", "comms"),
        default_skill="skill_digital_marketing_strategist",
        keywords=("marketing", "digital marketing", "seo", "ad", "ads", "meta ads", "google ads", "roas", "cpa", "ctr", "funnel", "campaign", "social media", "instagram", "copywriting", "email campaign", "landing page", "growth", "lead"),
    ),
    DomainSpec(
        id="business_ops",
        name="Business & Strategy",
        badge="Active",
        guarded=False,
        desc="MRR/ARR/churn/runway modeling, invoice prioritization, and decision memos.",
        prompt="Run a business growth analysis covering unit economics, priorities, and next milestones",
        tool_groups=("workspace", "cognitive"),
        default_skill="skill_business_growth_analyst",
        keywords=("business", "revenue", "mrr", "arr", "churn", "runway", "pricing", "invoice", "stripe", "profit", "margin", "proposal", "client", "roadmap", "kpi", "okr", "strategy", "sales", "finance", "saas"),
    ),
    DomainSpec(
        id="self_thinking",
        name="Self-Thinking Planner",
        badge="Active",
        guarded=False,
        desc="Decomposes complex goals into parallel DAGs, critic checks, and Dot questions.",
        prompt="Decompose a multi-step autonomous mission with verification gates and clarifying questions",
        tool_groups=("cognitive", "dot", "overlay"),
        default_skill="skill_self_thinking_decomposer",
        keywords=("plan", "decompose", "think", "reason", "research", "design", "architect", "brainstorm", "goal", "mission", "autonomous", "self"),
    ),
)

_HIGH_IMPACT_TERMS = (
    "delete", "remove", "rm ", "drop ", "wipe", "format",
    "send email", "send message", "send dm", "send sms", "publish", "post live",
    "charge", "pay", "transfer", "trade", "buy ", "sell ", "budget",
    "sudo", "root", "chmod", "chown", "firewall", "iptables",
    "pentest", "scan ", "nmap", "nuclei", "sqlmap", "hydra",
)

_AMBIGUITY_HINTS: dict[str, tuple[str, list[str]]] = {
    "video_media_studio": ("Which output format and duration should I target?", ["9:16 Vertical (60s)", "16:9 YouTube (8-12m)", "1:1 Social (30s)"]),
    "digital_marketing": ("What primary conversion goal should this campaign optimize for?", ["Leads / Signups", "Direct Purchases", "Brand Awareness"]),
    "cybersecurity_defense": ("Confirm you own or have written authorization for the target host/network.", ["Localhost / My own asset", "Staging / Lab environment", "Dry-run checklist only"]),
    "business_ops": ("Should I optimize for near-term cash flow or faster growth?", ["Profitability / Cash flow", "Balanced growth", "Aggressive acquisition"]),
    "system_automation": ("Should I run read-only diagnostics first or prepare an automated job?", ["Read-only check first", "Draft automation script", "Schedule with approval"]),
}


class AutonomousPlanner:
    """Self-thinking multi-domain planner with critic validation & Dot question generation."""

    def __init__(self, skill_forge: Any = None) -> None:
        self.skill_forge = skill_forge
        self._specs = {s.id: s for s in DOMAIN_SPECS}

    def domain_cards(self) -> list[dict[str, Any]]:
        return [
            {
                "id": s.id,
                "name": s.name,
                "badge": s.badge,
                "guarded": s.guarded,
                "desc": s.desc,
                "prompt": s.prompt,
                "tool_groups": list(s.tool_groups),
                "default_skill": s.default_skill,
            }
            for s in DOMAIN_SPECS
        ]

    def classify_domains(self, goal: str) -> list[DomainSpec]:
        low = (goal or "").lower()
        scored: list[tuple[int, DomainSpec]] = []
        for spec in DOMAIN_SPECS:
            hits = sum(1 for kw in spec.keywords if kw in low)
            if hits > 0:
                scored.append((hits, spec))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return [self._specs["self_thinking"]]
        return [spec for _, spec in scored[:3]]

    def _detect_approval_gates(self, goal: str, domains: list[DomainSpec]) -> list[str]:
        low = (goal or "").lower()
        gates: list[str] = []
        for term in _HIGH_IMPACT_TERMS:
            if term in low:
                gates.append(f"Review Pause before '{term.strip()}' action")
        if any(d.id == "cybersecurity_defense" for d in domains):
            gates.append("Confirm target ownership/authorization (defensive/authorized scope only)")
        return list(dict.fromkeys(gates))

    def _build_steps(self, goal: str, domains: list[DomainSpec], gates: list[str]) -> list[dict[str, Any]]:
        primary = domains[0]
        steps: list[dict[str, Any]] = [
            {
                "step": 1,
                "phase": "observe",
                "action": "Gather real host/workspace context, screen state (if relevant), and verify available tools.",
                "tool_groups": list(dict.fromkeys(g for d in domains for g in d.tool_groups)),
                "requires_approval": False,
                "verify": "Observed real context with zero assumed values.",
            },
            {
                "step": 2,
                "phase": "skill_plan",
                "action": f"Invoke `{primary.default_skill}` to generate a structured {primary.name} blueprint for: {goal[:140]}",
                "skill": primary.default_skill,
                "requires_approval": False,
                "verify": "Structured plan validated with concrete metrics, dependencies, and rollback notes.",
            },
            {
                "step": 3,
                "phase": "execute_reversible",
                "action": "Execute safe, read-only, or draft creation steps autonomously (dry-run, local drafts, reports, diagnostics).",
                "requires_approval": False,
                "verify": "Artifacts exist on disk or tool returned verified `ok=True` evidence.",
            },
        ]
        if gates:
            steps.append({
                "step": 4,
                "phase": "review_pause",
                "action": "Pause and show an Approval Card summarizing exact impact before irreversible, external, or privileged execution.",
                "gates": gates,
                "requires_approval": True,
                "verify": "Explicit user approval received via ApprovalCard or chat.",
            })
            exec_step_num = 5
        else:
            exec_step_num = 4

        steps.append({
            "step": exec_step_num,
            "phase": "verify_and_learn",
            "action": "Verify post-action outputs, log results to AuditLogger, surface next proactive steps via Dot.",
            "requires_approval": False,
            "verify": "Post-action evidence checked; no hallucinated claims.",
        })
        return steps

    def critique_plan(self, goal: str, plan: dict[str, Any]) -> dict[str, Any]:
        """Self-reflection critic checking scope clarity, safety gates, and skill availability."""
        issues: list[str] = []
        suggestions: list[str] = []
        primary_domain = (plan.get("domains") or ["self_thinking"])[0]
        if len((goal or "").strip().split()) < 4:
            issues.append("Goal statement is brief and may be underspecified.")
            suggestions.append("Ask one clarifying Dot question before executing changes.")
        if primary_domain == "cybersecurity_defense":
            if not any("authorization" in g.lower() for g in plan.get("approval_gates", [])):
                issues.append("Defensive security scope confirmation missing.")
            suggestions.append("Keep execution strictly defensive/authorized; block offensive flags and require VICTOR_ALLOW_CYBER_CLI=1 for CLI scanners.")
        if not plan.get("steps"):
            issues.append("Plan contains zero executable steps.")
        low = (goal or "").lower()
        if any(k in low for k in ("live", "production", "publish", "email", "ad budget", "trade")):
            suggestions.append("Stage a dry-run preview or draft before committing live external changes.")
        return {
            "passed": not issues or (len(issues) == 1 and "brief" in issues[0]),
            "issues": issues,
            "suggestions": suggestions,
        }

    def plan_mission(self, goal: str) -> dict[str, Any]:
        """Generate a complete multi-domain autonomous plan, critic report, and Dot clarifying question."""
        cleaned_goal = re.sub(r"\s+", " ", (goal or "").strip())
        if not cleaned_goal:
            return {"ok": False, "error": "Goal must not be empty."}

        domains = self.classify_domains(cleaned_goal)
        gates = self._detect_approval_gates(cleaned_goal, domains)
        steps = self._build_steps(cleaned_goal, domains, gates)
        tool_groups = list(dict.fromkeys(g for d in domains for g in d.tool_groups))
        skills = list(dict.fromkeys(d.default_skill for d in domains))

        clarifying: dict[str, Any] | None = None
        hint = _AMBIGUITY_HINTS.get(domains[0].id)
        if hint and (domains[0].guarded or len(cleaned_goal.split()) < 9):
            clarifying = {"question": hint[0], "options": hint[1]}

        plan: dict[str, Any] = {
            "ok": True,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "goal": cleaned_goal,
            "domains": [d.id for d in domains],
            "domain_names": [d.name for d in domains],
            "required_tool_groups": tool_groups,
            "recommended_skills": skills,
            "approval_gates": gates,
            "requires_approval": bool(gates),
            "clarifying_question": clarifying,
            "steps": steps,
        }
        plan["critic"] = self.critique_plan(cleaned_goal, plan)
        return plan

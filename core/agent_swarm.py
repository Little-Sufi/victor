"""Multi-Agent Swarms & Synchronized Engineering Engine for VICTOR."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from core.app_config import get_project_root

logger = logging.getLogger("victor.swarm")

SWARM_ROLES = [
    ("architect", "System Architect", "Break down the objective into concrete files, interfaces, and checks."),
    ("engineer", "Lead Engineer", "Implement or update code cleanly using registered filesystem/coding tools."),
    ("security", "CyberSecurity Auditor", "Review targets and outputs for vulnerabilities, secrets, and hardening."),
    ("verifier", "QA & Verifier", "Validate syntax, run tests/checks, and report verified facts only."),
]


class AgentSwarmEngine:
    """Orchestrates real multi-role agent swarms in VICTOR using configured LLM & tool runtimes."""

    def __init__(self, tool_runtime: Any = None, ollama_host: str | None = None) -> None:
        self.tool_runtime = tool_runtime
        self.ollama_host = ollama_host
        self.active_swarms: dict[str, dict[str, Any]] = {}

    def deploy_swarm(
        self,
        objective: str,
        agents_count: int = 4,
        model_overrides: dict[str, str] | None = None,
        execute: bool = True,
    ) -> str:
        """Deploy and optionally run a real multi-agent swarm (Architect, Engineer, CyberSecurity, Verifier)."""
        from core.ollama_agent import VictorOllamaAgent

        roles = SWARM_ROLES[: max(1, min(int(agents_count), len(SWARM_ROLES)))]
        overrides = model_overrides or {}
        swarm_id = f"swarm_{abs(hash(objective)) % 100000}"

        probe = VictorOllamaAgent(ollama_host=self.ollama_host, tool_runtime=self.tool_runtime)
        default_model = probe.resolve_model()

        if not execute or not default_model and not overrides:
            roster = [
                {"id": f"{swarm_id}_{r_id}", "role": label, "model": overrides.get(r_id, default_model or "unconfigured")}
                for r_id, label, _ in roles
            ]
            self.active_swarms[swarm_id] = {"objective": objective, "agents": roster, "status": "READY"}
            return json.dumps({
                "swarm_id": swarm_id,
                "objective": objective,
                "status": "NO_LOCAL_MODEL" if not default_model and not overrides else "CONFIGURED",
                "agents": roster,
                "note": "Start Ollama (or pass model_overrides) to execute live multi-agent inference.",
            }, indent=2)

        rolling_context = ""
        results: list[dict[str, Any]] = []
        for r_id, label, instr in roles:
            model = overrides.get(r_id) or default_model
            agent = VictorOllamaAgent(model_name=model, ollama_host=self.ollama_host, tool_runtime=self.tool_runtime)
            prompt = f"Role: {label}\nObjective: {objective}\nInstructions: {instr}"
            if rolling_context:
                prompt += f"\n\nPrior Swarm Outputs:\n{rolling_context[:4000]}"
            try:
                res = agent.run_agentic_chat(prompt, max_steps=4)
                results.append({
                    "role": label,
                    "model": res.get("model", model),
                    "ok": res.get("ok", False),
                    "tool_events": res.get("tool_events", []),
                    "reply": res.get("reply", ""),
                })
                rolling_context += f"\n\n[{label}]: {res.get('reply', '')}"
            except Exception as exc:
                results.append({"role": label, "model": model, "ok": False, "error": str(exc)})

        self.active_swarms[swarm_id] = {"objective": objective, "results": results, "status": "COMPLETED"}
        return json.dumps({
            "swarm_id": swarm_id,
            "objective": objective,
            "status": "COMPLETED",
            "agents_executed": len(results),
            "results": results,
        }, indent=2)

    def design_and_build_website(self, project_name: str, requirements: str, output_dir: str | None = None) -> str:
        """Create real starter web application files on disk tailored to requirements."""
        slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in project_name.strip()) or "victor_site"
        base = Path(output_dir).expanduser().resolve() if output_dir else (get_project_root() / "data" / "generated_sites" / slug)
        base.mkdir(parents=True, exist_ok=True)

        index_html = base / "index.html"
        styles_css = base / "styles.css"
        index_html.write_text(
            f"<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n  <meta charset=\"UTF-8\" />\n"
            f"  <title>{project_name}</title>\n  <link rel=\"stylesheet\" href=\"styles.css\" />\n</head>\n"
            f"<body>\n  <main>\n    <h1>{project_name}</h1>\n    <p>{requirements}</p>\n  </main>\n</body>\n</html>\n",
            encoding="utf-8",
        )
        styles_css.write_text(
            "body{font-family:system-ui,sans-serif;background:#090d16;color:#e2e8f0;margin:40px;}"
            "main{max-width:780px;margin:auto;padding:24px;border:1px solid #1e293b;border-radius:12px;background:#0f172a;}\n",
            encoding="utf-8",
        )
        return json.dumps({
            "project": project_name,
            "status": "COMPLETED",
            "output_dir": str(base),
            "files_created": [str(index_html), str(styles_css)],
        }, indent=2)

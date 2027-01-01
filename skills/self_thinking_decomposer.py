"""Self-thinking mission decomposer turning complex objectives into execution DAGs."""

from __future__ import annotations

import re


def run(objective: str = "", constraints: list | None = None) -> dict:
    """Decompose any high-level goal into phases, dependencies, and verification gates."""
    goal = re.sub(r"\s+", " ", (objective or "").strip())
    if not goal:
        return {"ok": False, "error": "Provide a non-empty objective."}
    cons = [str(c).strip() for c in (constraints or []) if str(c).strip()]

    milestones = [
        {"id": "M1", "title": "Discover & verify context", "depends_on": [], "parallel": True, "gate": "All assumptions backed by real tool evidence"},
        {"id": "M2", "title": "Select domain tools & draft blueprint", "depends_on": ["M1"], "parallel": False, "gate": "Safety, scope, and permission checks reviewed"},
        {"id": "M3", "title": "Execute reversible draft/build track", "depends_on": ["M2"], "parallel": True, "gate": "Zero errors on dry-run / unit checks"},
        {"id": "M4", "title": "Human review pause for irreversible actions", "depends_on": ["M3"], "parallel": False, "gate": "ApprovalCard resolved if external/destructive/privileged"},
        {"id": "M5", "title": "Verify outcome & persist learnings", "depends_on": ["M4"], "parallel": False, "gate": "Verified artifacts and crisp status summary"},
    ]
    questions = []
    if len(goal.split()) < 6:
        questions.append("What exact success metric or deliverable defines 'done' for this mission?")
    if not cons:
        questions.append("Are there budget, deadline, or target-environment constraints I should honor?")

    return {
        "ok": True,
        "objective": goal,
        "constraints": cons,
        "milestones": milestones,
        "clarifying_questions": questions,
    }

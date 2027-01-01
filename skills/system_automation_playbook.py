"""System automation playbook generator for safe, reversible OS workflows."""

from __future__ import annotations


def run(task: str = "system health check", schedule: str = "on-demand", target_os: str = "linux") -> dict:
    """Build a structured automation blueprint with rollback and verification steps."""
    clean_task = (task or "system health check").strip()
    os_name = (target_os or "linux").strip().lower()
    sched = (schedule or "on-demand").strip().lower()

    if "win" in os_name:
        scheduler_hint = "Task Scheduler (`schtasks /Create ...`) or PowerShell ScheduledJob"
    elif "mac" in os_name or "darwin" in os_name:
        scheduler_hint = "launchd user agent (`~/Library/LaunchAgents/*.plist`)"
    else:
        scheduler_hint = "systemd user timer (`~/.config/systemd/user/*.timer`) or cron"

    return {
        "ok": True,
        "task": clean_task,
        "target_os": os_name,
        "schedule": sched,
        "scheduler_hint": scheduler_hint,
        "steps": [
            {"id": "preflight", "action": f"Snapshot baseline state before running '{clean_task}'", "reversible": True},
            {"id": "dry_run", "action": "Execute dry-run / read-only preview and inspect diffs or counts", "reversible": True},
            {"id": "approval_gate", "action": "Request ApprovalCard if deleting files, modifying system configs, or elevating privileges", "reversible": False},
            {"id": "execute", "action": "Run idempotent argv-only command with timeout and structured log output", "reversible": True},
            {"id": "verify", "action": "Verify exit code 0, expected output artifacts, and CPU/RAM/disk health", "reversible": True},
        ],
        "rollback": [
            "Keep timestamped backups before altering config files.",
            "Disable timer/cron immediately on repeated non-zero exit codes.",
        ],
    }

# 👁️ Vision, Screen Recon & Permissioned Automation

VICTOR can take one-off screen/webcam snapshots or stream frames to Gemini
Live. The desktop automation tools use the captured screen only to locate
targets; destructive or privileged actions still pass through the permission
policy in `config/permissions.json`.

## Vision tools

- `capture_screen()` — captures the native display and sends it to the active
  multimodal session.
- `capture_camera()` — captures a webcam snapshot.
- `start_screen_monitoring()` / `stop_screen_monitoring()` — control a periodic
  screen stream.
- `start_camera_monitoring()` / `stop_camera_monitoring()` — control a periodic
  webcam stream.

## Permission model

Read-only inspection and market analysis can be allowed by policy. Process
termination, arbitrary shell commands, package installation, filesystem writes,
and scheduling can be configured as `allow`, `ask`, or `deny`.

When a tool returns `approval_required`, VICTOR has not executed the action.
The user can grant that category with `grant_permission` or edit the policy
file directly. Every decision is written to `data/audit.jsonl`.

## Privacy

Camera and screen monitoring are opt-in runtime features. They stop when the
session stops, and frames are sent only to the configured provider session.

# 🛡️ Trusted Autonomy & Safety Boundaries

VICTOR runs in trusted execution mode for routine desktop work. It can use the
keyboard, mouse, camera, gesture system, shell, process tools, background jobs,
research, and scheduler without repeating approval prompts. Every permission
category defaults to `allow`, and research/query tools apply no content
filtering.

The only remaining guard is the operating-system protection layer in
`core/safety.py`. VICTOR blocks:

- Windows, System32, Program Files, ProgramData, Boot, and equivalent protected roots
- Critical processes such as `lsass.exe`, `csrss.exe`, `wininit.exe`, and `services.exe`
- Arbitrary delete/remove/format commands
- Shutdown, reboot, disk-partition, boot-configuration, and registry-delete commands

The assistant may act proactively through monitoring and scheduled tools when
`autonomy_enabled` is true. Actions and safety blocks are written to
`data/audit.jsonl`.

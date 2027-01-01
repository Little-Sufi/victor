# 🛡️ Trusted Autonomy & Safety Boundaries

VICTOR runs in **operational autonomy mode** (`trusted_execution: true` in `config/permissions.json`) so everyday work executes rapidly without nagging approval prompts:

* **Auto-allowed (`"allow"`):** `desktop_control`, `shell_command`, `filesystem_write`, `process_control`, `package_install`, `code_modification`, and routine media/file automation.
* **Approval-gated (`"ask"`):** `security_audit`, `financial_execution`, and `comms_send` (high-level security audits, money/billing actions, and outbound messages/emails require review or draft approval).

Two defensive layers remain active at all times:

1. **Hard OS safety layer (`core/safety.py`):** Blocks destructive shell commands, protected OS roots (`Windows`, `System32`, `/etc`, etc.), critical processes, shutdown/reboot, and disk-partition/registry deletes.
2. **Two-Tier Safeguard & Injection Shield (`core/safeguards.py` & `VictorMobileAutopilot`):**
   * Detects and blocks secret/API-key exfiltration and `curl | bash` style supply-chain chains.
   * Quarantines prompt-injection phrases in external emails, webhooks, plugin events, and Android notifications.
   * On Android, protects **OTP / 2FA verification codes** from auto-drafting or PC syncing.

Actions, drafts, and safety decisions are logged to `data/audit.jsonl` on desktop and in `victor_vault.db` on Android.
